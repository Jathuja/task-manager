import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthContext } from "../AuthContext";
import InboxPage from "../InboxPage";
import { NotificationProvider } from "../NotificationContext";
import SettingsPage from "../SettingsPage";
import { alertsApi, authApi, userApi } from "../api/services";
import { ToastProvider } from "../context/ToastContext";

jest.mock("../api/services", () => ({
  alertsApi: {
    list: jest.fn(),
    createWsTicket: jest.fn(),
    markRead: jest.fn(),
    dismiss: jest.fn(),
    clearAll: jest.fn(),
  },
  authApi: {
    resendVerification: jest.fn(),
  },
  userApi: {
    updateMe: jest.fn(),
    uploadProfilePicture: jest.fn(),
  },
}));

const mockedAlertsApi = alertsApi as jest.Mocked<typeof alertsApi>;
const mockedAuthApi = authApi as jest.Mocked<typeof authApi>;
const mockedUserApi = userApi as jest.Mocked<typeof userApi>;

describe("Notifications & Settings", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockedAlertsApi.list.mockResolvedValue([
      {
        id: "a1",
        title: "Task Overdue",
        message: "Finish quarterly report",
        type: "warning",
        is_read: false,
        created_at: new Date().toISOString(),
      },
      {
        id: "a2",
        title: "Task Updated",
        message: "Design review completed",
        type: "task_update",
        is_read: true,
        created_at: new Date().toISOString(),
      },
    ]);
    mockedAlertsApi.createWsTicket.mockRejectedValue(new Error("ws disabled in unit test"));
  });

  test("InboxPage filters by search query and persists dismiss action", async () => {
    mockedAlertsApi.dismiss.mockResolvedValue(undefined);

    render(
      <ToastProvider>
        <AuthContext.Provider
          value={{
            user: { id: "u1", username: "alice", email: "alice@example.com" },
            loading: false,
            sessionMessage: null,
            clearSessionMessage: jest.fn(),
            loginWithToken: jest.fn(),
            refreshUser: jest.fn(),
            updateLocalUser: jest.fn(),
            logout: jest.fn(),
          }}
        >
          <NotificationProvider>
            <MemoryRouter>
              <InboxPage />
            </MemoryRouter>
          </NotificationProvider>
        </AuthContext.Provider>
      </ToastProvider>
    );

    expect(await screen.findByText("Finish quarterly report")).toBeInTheDocument();
    expect(screen.getByText("Design review completed")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/search notifications/i), {
      target: { value: "quarterly" },
    });
    expect(screen.queryByText("Design review completed")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /dismiss "task overdue"/i }));
    await waitFor(() => {
      expect(mockedAlertsApi.dismiss).toHaveBeenCalledWith("a1");
    });
  });

  test("SettingsPage displays pending_email resend and requires old_password on email change", async () => {
    mockedAuthApi.resendVerification.mockResolvedValue({ message: "Verification sent." });
    mockedUserApi.updateMe.mockResolvedValue({
      id: "u1",
      username: "alice",
      email: "alice@example.com",
      pending_email: "alice.new@example.com",
      auth_provider: "local",
    });

    render(
      <ToastProvider>
        <AuthContext.Provider
          value={{
            user: {
              id: "u1",
              username: "alice",
              email: "alice@example.com",
              pending_email: "alice.pending@example.com",
              email_verified: true,
              auth_provider: "local",
            },
            loading: false,
            sessionMessage: null,
            clearSessionMessage: jest.fn(),
            loginWithToken: jest.fn(),
            refreshUser: jest.fn(),
            updateLocalUser: jest.fn(),
            logout: jest.fn(),
          }}
        >
          <NotificationProvider>
            <MemoryRouter>
              <SettingsPage />
            </MemoryRouter>
          </NotificationProvider>
        </AuthContext.Provider>
      </ToastProvider>
    );

    expect(screen.getByText("alice.pending@example.com")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /resend link/i }));
    await waitFor(() => {
      expect(mockedAuthApi.resendVerification).toHaveBeenCalledWith("alice.pending@example.com");
    });

    // Changing email reveals current password prompt
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "alice.new@example.com" },
    });
    expect(screen.getByLabelText(/current password \(required to change email\)/i)).toBeInTheDocument();
  });
});
