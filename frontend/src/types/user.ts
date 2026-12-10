export interface User {
  id: number;
  username: string;
  nickname: string;
  email: string | null;
  email_verified: boolean;
  created_at: string;
}

export interface CreateUserRequest {
  username: string;
  password: string;
  nickname?: string;
  email?: string;
}

export interface RegisterResponse extends User {
  verification_required: boolean;
  dev_code?: string | null;
}

export interface AuthConfig {
  require_email_verification: boolean;
}

export interface CodeSentResponse {
  sent: boolean;
  dev_code?: string | null;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface ApiError {
  detail: string;
}
