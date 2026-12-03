export type StoreAccess = { store_id: string; name: string; role_code: string };
export type CurrentUser = {
  account: { id: string; display_name: string; preferred_mode: 'customer' | 'store' };
  available_stores: StoreAccess[];
};

export class AuthApiError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

async function request<T>(path: string, method = 'GET', body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/auth${path}`, {
      method,
      credentials: 'include',
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new AuthApiError('NETWORK_ERROR', '인증 서버에 연결할 수 없습니다. API 실행 상태를 확인해 주세요.');
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const code = payload?.error?.code || 'REQUEST_FAILED';
    throw new AuthApiError(code, authErrorMessage(code));
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

export function authErrorMessage(code: string): string {
  const messages: Record<string, string> = {
    AUTH_REQUIRED: '로그인이 필요합니다.',
    INVALID_CREDENTIALS: '이메일 또는 비밀번호를 확인해 주세요.',
    INVALID_EMAIL: '올바른 이메일 주소를 입력해 주세요.',
    INVALID_MOCK_PROOF: '가상 인물 확인 코드가 올바르지 않습니다.',
    INVALID_VERIFICATION_TICKET: '본인확인 시간이 만료됐습니다. 다시 시도해 주세요.',
    PERSON_ALREADY_REGISTERED: '이미 가입된 가상 인물입니다. 기존 계정으로 로그인해 주세요.',
    LOCAL_IDENTITY_EXISTS: '이미 가입된 이메일입니다. 로그인해 주세요.',
    ACCOUNT_INACTIVE: '사용할 수 없는 계정입니다.',
    STORE_ACCESS_DENIED: '이 매장에 접근할 권한이 없습니다.',
    NOT_FOUND: '개발용 mock 인증이 활성화되지 않았습니다.',
    CSRF_REJECTED: '요청 출처가 허용되지 않았습니다.',
    PERSON_KEY_SECRET_NOT_CONFIGURED: '개발용 인증 설정이 필요합니다.',
    DATABASE_UNAVAILABLE: '데이터베이스에 연결할 수 없습니다.',
    DATABASE_NOT_CONFIGURED: '데이터베이스 설정이 필요합니다.',
  };
  return messages[code] || '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}

export const getCurrentUser = () => request<CurrentUser>('/me');
export const checkStoreAccess = (storeId: string) => request<{ store_id: string; role_code: string }>(`/stores/${encodeURIComponent(storeId)}/access`);
export const loginLocal = (email: string, password: string) => request<{ account_id: string }>('/local/login', 'POST', { email, password });
export const verifyMockPerson = (proof_code: string) => request<{ verification_ticket: string }>('/identity/mock', 'POST', { proof_code });
export const signupLocal = (data: { email: string; password: string; display_name: string; preferred_mode: 'customer' | 'store'; verification_ticket: string }) => request<{ account_id: string }>('/local/signup', 'POST', data);
export const logout = () => request<void>('/logout', 'POST');
