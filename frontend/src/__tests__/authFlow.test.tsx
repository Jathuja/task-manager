import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi, type Mocked } from "vitest";
import AuthCallback from "../AuthCallback";
import { AuthContext } from "../AuthContext";
import Login from "../Login";
import Register from "../Register";
import VerifyEmailPage from "../VerifyEmailPage";
import { authApi } from "../api/services";
import { ToastProvider } from "../context/ToastContext";

vi.mock("../api/services", () => ({
  authApi: {
    login: vi.fn(),
    register: vi.fn(),
    verifyEmail: vi.fn(),
    resendVerification: vi.fn(),
    forgotPassword: vi.fn(),
    resetPassword: vi.fn(),
    getGoogleStatus: vi.fn(),
    getGoogleLoginUrl: vi.fn(() => "http://localhost:8000/auth/google/login"),
    exchangeGoogleCode: vi.fn(),
  },
}));

const mockedAuthApi = authApi as Mocked<typeof authApi>;

function renderWithProviders(ui: React.ReactElement, initialEntries = ["/"]) {
  const loginWithToken = vi.fn().mockResolvedValue({
    id: "u1",
    username: "alice",
    email: "alice@example.com",
  });
  const refreshUser = vi.fn().mockResolvedValue(null);

  return {
    loginWithToken,
    refreshUser,
    ...render(
      <ToastProvider>
        <AuthContext.Provider
          value={{
            user: null,
            loading: false,
            sessionMessage: null,
            clearSessionMessage: vi.fn(),
            loginWithToken,
            refreshUser,
            updateLocalUser: vi.fn(),
            logout: vi.fn(),
          }}
        >
          <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
        </AuthContext.Provider>
      </ToastProvider>
    ),
  };
}

describe("Authentication flows", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedAuthApi.getGoogleStatus.mockResolvedValue({ configured: false });
  });

  test("Login renders and shows resend-verification box when backend returns 403 unverified", async () => {
    mockedAuthApi.login.mockRejectedValue({
      isAxiosError: true,
      response: {
        status: 403,
        data: { detail: "Please verify your email address before signing in." },
      },
    });
    mockedAuthApi.resendVerification.mockResolvedValue({
      message: "Verification email sent.",
    });

    renderWithProviders(<Login />);

    fireEvent.change(screen.getByLabelText(/username/i), { target: { value: "alice" } });
    fireEvent.change(screen.getByLabelText(/^password/i), { target: { value: "SecurePass123" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    expect(
      await screen.findByText(/please verify your email address before signing in/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/need a new verification link/i)).toBeInTheDocument();
  });

  test("Register enforces password policy and shows verification-pending screen on success", async () => {
    mockedAuthApi.register.mockResolvedValue({
      id: "u2",
      username: "bob_01",
      email: "bob@example.com",
      email_verified: false,
    });

    renderWithProviders(<Register />);

    fireEvent.change(screen.getByLabelText(/username/i), { target: { value: "bob_01" } });
    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "bob@example.com" } });
    fireEvent.change(screen.getByLabelText(/^password/i), { target: { value: "short" } });
    fireEvent.click(screen.getByRole("button", { name: /sign up/i }));

    expect(await screen.findByText(/between 8 and 128 characters/i)).toBeInTheDocument();
    expect(mockedAuthApi.register).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/^password/i), { target: { value: "StrongPass99" } });
    fireEvent.click(screen.getByRole("button", { name: /sign up/i }));

    expect(await screen.findByRole("heading", { name: /check your email/i })).toBeInTheDocument();
    expect(screen.getByText("bob@example.com")).toBeInTheDocument();
  });

  test("VerifyEmailPage requires explicit confirmation before consuming token", async () => {
    mockedAuthApi.verifyEmail.mockResolvedValue({
      message: "Email verified successfully",
      email: "bob@example.com",
      email_verified: true,
    });

    renderWithProviders(
      <Routes>
        <Route path="/verify-email" element={<VerifyEmailPage />} />
      </Routes>,
      ["/verify-email?token=valid-token-0123456789"]
    );

    // Must NOT auto-consume on mount (scanner/prefetch protection)
    expect(mockedAuthApi.verifyEmail).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /verify email address/i }));

    await waitFor(() => {
      expect(mockedAuthApi.verifyEmail).toHaveBeenCalledWith("valid-token-0123456789");
    });
    expect(await screen.findByText(/email verified/i)).toBeInTheDocument();
  });

  test("AuthCallback exchanges single-use code once and logs user in", async () => {
    mockedAuthApi.exchangeGoogleCode.mockResolvedValue({
      access_token: "oauth-jwt-token",
      token_type: "bearer",
    });

    const { loginWithToken } = renderWithProviders(
      <Routes>
        <Route path="/auth/callback" element={<AuthCallback />} />
        <Route path="/dashboard" element={<div>Dashboard Home</div>} />
      </Routes>,
      ["/auth/callback?code=single-use-code-123"]
    );

    await waitFor(() => {
      expect(mockedAuthApi.exchangeGoogleCode).toHaveBeenCalledWith("single-use-code-123");
      expect(loginWithToken).toHaveBeenCalledWith("oauth-jwt-token");
    });
    expect(await screen.findByText("Dashboard Home")).toBeInTheDocument();
  });
});
