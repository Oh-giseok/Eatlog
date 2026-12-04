export type StoreAccess = { store_id: string; name: string; role_code: string };
export type CurrentUser = {
  account: { id: string; status: string; preferred_mode: 'customer' | 'store'; display_name: string };
  available_stores: StoreAccess[];
};

export class AuthApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...init.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const error = body?.error || {};
    const code = error.code || `HTTP_${response.status}`;
    const messages: Record<string, string> = {
      AUTH_REQUIRED: '로그인이 필요합니다.', INVALID_CREDENTIALS: '이메일 또는 비밀번호를 확인해 주세요.',
      ACCOUNT_INACTIVE: '이용이 정지된 계정입니다.', PERSON_ALREADY_REGISTERED: '이미 가입된 본인확인 정보입니다. 기존 계정으로 로그인해 주세요.',
      LOCAL_IDENTITY_EXISTS: '이미 사용 중인 이메일입니다.', INVALID_MOCK_PROOF: 'mock 테스트 코드를 확인해 주세요.',
      INVALID_VERIFICATION_TICKET: '인증 티켓이 만료되었거나 이미 사용되었습니다. 본인확인을 다시 진행해 주세요.',
      STORE_ACCESS_DENIED: '해당 매장에 대한 접근 권한이 없습니다.',
    };
    throw new AuthApiError(response.status, code, messages[code] || error.message || '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.');
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const getCurrentUser = () => request<CurrentUser>('/auth/me');
export const checkStoreAccess = (storeId: string) => request<{ store_id: string; role_code: string }>(`/auth/stores/${encodeURIComponent(storeId)}/access`);
export const loginLocal = (email: string, password: string) => request<{ account_id: string }>('/auth/local/login', { method: 'POST', body: JSON.stringify({ email, password }) });
export const verifyMockPerson = (proofCode: string) => request<{ verification_ticket: string; expires_in_seconds: number }>('/auth/identity/mock', { method: 'POST', body: JSON.stringify({ proof_code: proofCode }) });
export const signupLocal = (input: { email: string; password: string; display_name: string; preferred_mode: 'customer' | 'store'; verification_ticket: string }) => request<{ account_id: string }>('/auth/local/signup', { method: 'POST', body: JSON.stringify(input) });
export const logoutLocal = () => request<void>('/auth/logout', { method: 'POST' });
