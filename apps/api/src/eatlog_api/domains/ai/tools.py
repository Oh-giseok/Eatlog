"""Reserved stage-one domain registry; no business data tools are enabled."""

# Future domain tools must be introduced only after the shared service,
# authorization contract and integration tests have been reviewed.
SPECS = {}
MERCHANT_SPECS = {}


def execute(name, arguments, account_id, mode='customer', store_id=None):
    raise ValueError('Unknown or disallowed tool')
