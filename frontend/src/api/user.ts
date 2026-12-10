import { request } from "./client";
import type {
  AuthConfig,
  CodeSentResponse,
  CreateUserRequest,
  LoginRequest,
  RegisterResponse,
  TokenResponse,
  User,
} from "../types/user";

export function fetchAuthConfig(): Promise<AuthConfig> {
  return request<AuthConfig>("/users/config");
}

export function createUser(data: CreateUserRequest): Promise<RegisterResponse> {
  return request<RegisterResponse>("/users", { method: "POST", body: JSON.stringify(data) });
}

export function verifyEmail(email: string, code: string): Promise<{ verified: boolean }> {
  return request<{ verified: boolean }>("/users/verify-email", {
    method: "POST",
    body: JSON.stringify({ email, code }),
  });
}

export function resendCode(email: string, purpose: "register" | "reset"): Promise<CodeSentResponse> {
  return request<CodeSentResponse>("/users/resend-code", {
    method: "POST",
    body: JSON.stringify({ email, purpose }),
  });
}

export function forgotPassword(email: string): Promise<CodeSentResponse> {
  return request<CodeSentResponse>("/users/password/forgot", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function resetPassword(
  email: string,
  code: string,
  newPassword: string,
): Promise<{ reset: boolean }> {
  return request<{ reset: boolean }>("/users/password/reset", {
    method: "POST",
    body: JSON.stringify({ email, code, new_password: newPassword }),
  });
}

export function changePassword(
  oldPassword: string,
  newPassword: string,
): Promise<TokenResponse> {
  return request<TokenResponse>("/users/password/change", {
    method: "POST",
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
  });
}

export function login(data: LoginRequest): Promise<TokenResponse> {
  return request<TokenResponse>("/users/login", { method: "POST", body: JSON.stringify(data) });
}

export function fetchMe(): Promise<User> {
  return request<User>("/users/me");
}

export function updateMe(nickname: string): Promise<User> {
  return request<User>("/users/me", {
    method: "PATCH",
    body: JSON.stringify({ nickname }),
  });
}
