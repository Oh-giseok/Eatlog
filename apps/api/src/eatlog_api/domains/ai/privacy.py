"""Best-effort minimization at the external-model boundary, scoped to one request."""
import re
from uuid import uuid4

EMAIL = re.compile(r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b')
PHONE = re.compile(r'(?<!\d)(?:\+82[- .]?)?0?1[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)')
SECRET = re.compile(r'(?i)(?:bearer\s+\S+|(?:sk-|tvly-)[A-Za-z0-9_-]{12,}|(?:api[_ -]?key|access[_ -]?token|password|authorization)\s*[:=]\s*\S+)')
UUID_PATTERN = re.compile(r'(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b')
PRIVATE_KEYS = {'email','phone','contact_phone','phone_cipher','phone_lookup_hash','contact_snapshot',
                'contact_name_snapshot','account_id','current_account_id','booked_by_account_id',
                'requested_by_account_id','author_account_id','body','note','token','password','api_key',
                'customer_label','customer_labels','display_labels'}


class ModelBoundary:
    def __init__(self):
        self._aliases = {}
        self._reverse = {}

    def minimize_text(self, value):
        value = SECRET.sub('[보호된 인증정보]', value)
        value = EMAIL.sub('[이메일]', value)
        def alias(match):
            actual=match.group(0)
            if actual not in self._aliases:
                name=str(uuid4())
                self._aliases[actual]=name
                self._reverse[name]=actual
            return self._aliases[actual]
        # Redact phones only outside UUID spans: a UUID segment can otherwise
        # accidentally match a phone number and corrupt the reference.
        parts=[]; offset=0
        for match in UUID_PATTERN.finditer(value):
            parts.append(PHONE.sub('[전화번호]', value[offset:match.start()]))
            parts.append(alias(match)); offset=match.end()
        parts.append(PHONE.sub('[전화번호]', value[offset:]))
        return ''.join(parts)

    def minimize(self, value):
        if isinstance(value,dict):
            return {k:self.minimize(v) for k,v in value.items() if k.lower() not in PRIVATE_KEYS}
        if isinstance(value,list): return [self.minimize(x) for x in value]
        return self.minimize_text(value) if isinstance(value,str) else value

    def restore_references(self, value):
        if isinstance(value,dict): return {k:self.restore_references(v) for k,v in value.items()}
        if isinstance(value,list): return [self.restore_references(x) for x in value]
        if isinstance(value,str):
            return self._reverse.get(value,value)
        return value
