export type StoreAccess = { store_id: string; name: string; role_code: string };
export type SocialProvider = 'google' | 'naver' | 'kakao';
export type CurrentUser = {
  account: { id: string; status: string; preferred_mode: 'customer' | 'store'; display_name: string };
  available_stores: StoreAccess[];
};

export class AuthApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 12_000);
  try {
    const response = await fetch(`/api${path}`, {
      ...init,
      signal: init.signal ?? controller.signal,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...init.headers },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      const error = body?.error || {};
      const code = error.code || `HTTP_${response.status}`;
      throw new AuthApiError(response.status, code, authErrorMessage(code));
    }
    if (response.status === 204) return undefined as T;
    return await response.json() as T;
  } catch (cause) {
    if (cause instanceof AuthApiError) throw cause;
    if (controller.signal.aborted) {
      throw new AuthApiError(0, 'REQUEST_TIMEOUT', '인증 서버 응답이 12초 넘게 없습니다. API 실행 상태와 웹 프록시 포트를 확인해 주세요.');
    }
    throw new AuthApiError(0, 'NETWORK_ERROR', '인증 서버에 연결할 수 없습니다. API 실행 상태와 웹 프록시 포트를 확인해 주세요.');
  } finally {
    window.clearTimeout(timeout);
  }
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
    IDEMPOTENCY_CONFLICT: '같은 등록 요청으로 다른 매장 정보를 보낼 수 없습니다. 다시 확인해 주세요.',
    NOT_FOUND: '해당 인증 기능을 사용할 수 없습니다. 개발 설정을 확인해 주세요.',
    CSRF_REJECTED: '요청 출처가 허용되지 않았습니다.',
    PERSON_KEY_SECRET_NOT_CONFIGURED: '개발용 인증 설정이 필요합니다.',
    DATABASE_UNAVAILABLE: '데이터베이스에 연결할 수 없습니다.',
    DATABASE_NOT_CONFIGURED: '데이터베이스 설정이 필요합니다.',
    PROVIDER_NOT_CONFIGURED: '소셜 로그인 설정이 필요합니다.',
    PROVIDER_AUTH_FAILED: '소셜 로그인 확인에 실패했습니다. 다시 시도해 주세요.',
    INVALID_OAUTH_STATE: '로그인 요청이 만료됐습니다. 다시 시도해 주세요.',
    SOCIAL_SIGNUP_REQUIRED: '소셜 로그인부터 다시 시작해 주세요.',
    INVALID_SOCIAL_SIGNUP: '가입 시간이 만료됐습니다. 소셜 로그인부터 다시 시작해 주세요.',
    IDENTITY_ALREADY_LINKED: '이미 다른 계정에 연결된 로그인 수단입니다.',
  };
  return messages[code] || `요청을 처리하지 못했습니다. (${code})`;
}

export const getCurrentUser = () => request<CurrentUser>('/auth/me');
export const accountWithdrawal = (method: 'GET' | 'PUT' | 'DELETE') =>
  request<{ withdrawal_due_at: string | null }>('/auth/withdrawal', { method, cache: 'no-store' });
export const checkStoreAccess = (storeId: string) => request<{ store_id: string; role_code: string }>(`/auth/stores/${encodeURIComponent(storeId)}/access`);
export const registerStore = (data: { name: string; address: string }, key: string) => request<{ store_id: string; name: string; role_code: 'owner' }>('/stores', { method: 'POST', headers: { 'Idempotency-Key': key }, body: JSON.stringify(data) });
export const loginLocal = (email: string, password: string) => request<{ account_id: string }>('/auth/local/login', { method: 'POST', body: JSON.stringify({ email, password }) });
export const verifyMockPerson = (proof_code: string) => request<{ verification_ticket: string; expires_in_seconds: number }>('/auth/identity/mock', { method: 'POST', body: JSON.stringify({ proof_code }) });
export const signupLocal = (data: { email: string; password: string; display_name: string; preferred_mode: 'customer' | 'store'; verification_ticket: string }) => request<{ account_id: string }>('/auth/local/signup', { method: 'POST', body: JSON.stringify(data) });
export const logoutLocal = () => request<void>('/auth/logout', { method: 'POST' });
export const logout = logoutLocal;
export const startSocialLogin = (provider: SocialProvider) => { window.location.assign(`/api/auth/${provider}/start`); };
export const linkSocialLogin = (provider: SocialProvider) => { window.location.assign(`/api/auth/${provider}/link`); };
export const completeSocialSignup = (data: { display_name: string; preferred_mode: 'customer' | 'store'; verification_ticket: string }) => request<{ account_id: string }>('/auth/social/complete', { method: 'POST', body: JSON.stringify(data) });
