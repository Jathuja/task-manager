import { API_BASE_URL } from "../config/env";
import {
  ActivityLog,
  AlertItem,
  GoogleAuthStatus,
  Milestone,
  MilestonePayload,
  MonthlyTaskMetric,
  Project,
  ProjectPayload,
  Task,
  TaskPayload,
  TaskProgressStat,
  TaskReorderItem,
  TokenResponse,
  User,
  UserUpdatePayload,
} from "../types";
import { apiClient, refreshClient } from "./client";

export const authApi = {
  async login(username: string, password: string): Promise<TokenResponse> {
    const formData = new URLSearchParams();
    formData.append("username", username);
    formData.append("password", password);
    const res = await refreshClient.post<TokenResponse>("/login", formData);
    return res.data;
  },

  async register(payload: {
    username: string;
    email: string;
    password: string;
  }): Promise<User> {
    const res = await refreshClient.post<User>("/register", payload);
    return res.data;
  },

  async logout(revokeAll = false): Promise<void> {
    await apiClient.post("/auth/logout", { revoke_all: revokeAll });
  },

  async verifyEmail(token: string): Promise<{ message: string; email: string; email_verified: boolean }> {
    const res = await refreshClient.post("/auth/verify-email", { token });
    return res.data;
  },

  async resendVerification(email: string): Promise<{ message: string }> {
    const res = await refreshClient.post("/auth/resend-verification", { email });
    return res.data;
  },

  async forgotPassword(email: string): Promise<{ message: string }> {
    const res = await refreshClient.post("/forgot-password", { email });
    return res.data;
  },

  async resetPassword(token: string, newPassword: string): Promise<{ message: string }> {
    const res = await refreshClient.post("/reset-password", {
      token,
      new_password: newPassword,
    });
    return res.data;
  },

  async getGoogleStatus(): Promise<GoogleAuthStatus> {
    const res = await refreshClient.get<GoogleAuthStatus>("/auth/google/status");
    return res.data;
  },

  getGoogleLoginUrl(): string {
    return `${API_BASE_URL}/auth/google/login`;
  },

  async exchangeGoogleCode(code: string): Promise<TokenResponse> {
    const res = await refreshClient.post<TokenResponse>("/auth/google/exchange", { code });
    return res.data;
  },
};

export const userApi = {
  async getMe(): Promise<User> {
    const res = await apiClient.get<User>("/users/me");
    return res.data;
  },

  async updateMe(payload: UserUpdatePayload): Promise<User> {
    const res = await apiClient.put<User>("/users/update", payload);
    return res.data;
  },

  async uploadProfilePicture(file: File): Promise<{ profile_picture_url: string; message?: string }> {
    const formData = new FormData();
    formData.append("file", file);
    const res = await apiClient.post<{ profile_picture_url: string; message?: string }>(
      "/users/profile-picture",
      formData,
      {
        headers: { "Content-Type": "multipart/form-data" },
      }
    );
    return res.data;
  },
};

export const tasksApi = {
  async list(projectId?: string): Promise<Task[]> {
    const res = await apiClient.get<Task[]>("/api/v1/tasks", {
      params: projectId ? { project_id: projectId } : undefined,
    });
    return res.data;
  },

  async create(payload: TaskPayload): Promise<Task> {
    const res = await apiClient.post<Task>("/api/v1/tasks", payload);
    return res.data;
  },

  async update(taskId: string | number, payload: Partial<TaskPayload>): Promise<Task> {
    const res = await apiClient.put<Task>(`/api/v1/tasks/${encodeURIComponent(String(taskId))}`, payload);
    return res.data;
  },

  async reorder(items: TaskReorderItem[]): Promise<Task[]> {
    const res = await apiClient.put<Task[]>("/api/v1/tasks/reorder", { items });
    return res.data;
  },

  async remove(taskId: string | number): Promise<void> {
    await apiClient.delete(`/api/v1/tasks/${encodeURIComponent(String(taskId))}`);
  },

  async progress(projectId: string): Promise<TaskProgressStat[]> {
    const res = await apiClient.get<TaskProgressStat[]>(
      `/api/v1/tasks/progress/${encodeURIComponent(projectId)}`
    );
    return res.data;
  },
};

export const projectsApi = {
  async list(): Promise<Project[]> {
    const res = await apiClient.get<Project[]>("/api/v1/projects");
    return res.data;
  },

  async getById(projectId: string): Promise<Project> {
    const res = await apiClient.get<Project>(`/api/v1/projects/${encodeURIComponent(projectId)}`);
    return res.data;
  },

  async create(payload: ProjectPayload): Promise<Project> {
    const res = await apiClient.post<Project>("/api/v1/projects", payload);
    return res.data;
  },

  async update(projectId: string, payload: Partial<ProjectPayload>): Promise<Project> {
    const res = await apiClient.put<Project>(
      `/api/v1/projects/${encodeURIComponent(projectId)}`,
      payload
    );
    return res.data;
  },

  async remove(projectId: string): Promise<void> {
    await apiClient.delete(`/api/v1/projects/${encodeURIComponent(projectId)}`);
  },
};

export const milestonesApi = {
  async list(projectId?: string): Promise<Milestone[]> {
    const res = await apiClient.get<Milestone[]>("/api/v1/milestones", {
      params: projectId ? { project_id: projectId } : undefined,
    });
    return res.data;
  },

  async create(payload: MilestonePayload): Promise<Milestone> {
    const res = await apiClient.post<Milestone>("/api/v1/milestones", payload);
    return res.data;
  },

  async update(milestoneId: string, payload: Partial<MilestonePayload>): Promise<Milestone> {
    const res = await apiClient.put<Milestone>(
      `/api/v1/milestones/${encodeURIComponent(milestoneId)}`,
      payload
    );
    return res.data;
  },

  async remove(milestoneId: string): Promise<void> {
    await apiClient.delete(`/api/v1/milestones/${encodeURIComponent(milestoneId)}`);
  },
};

export const activityApi = {
  async list(params?: { project_id?: string; limit?: number; skip?: number }): Promise<ActivityLog[]> {
    const res = await apiClient.get<ActivityLog[]>("/api/v1/activity", { params });
    return res.data;
  },
};

export const alertsApi = {
  async list(): Promise<AlertItem[]> {
    const res = await apiClient.get<AlertItem[]>("/api/v1/alerts");
    return res.data;
  },

  async createWsTicket(): Promise<{ ticket: string; expires_in: number }> {
    const res = await apiClient.post<{ ticket: string; expires_in: number }>("/api/v1/alerts/ws-ticket");
    return res.data;
  },

  async markRead(alertId: string): Promise<void> {
    await apiClient.put(`/api/v1/alerts/${encodeURIComponent(alertId)}/read`);
  },

  async dismiss(alertId: string): Promise<void> {
    await apiClient.delete(`/api/v1/alerts/${encodeURIComponent(alertId)}`);
  },

  async clearAll(): Promise<void> {
    await apiClient.delete("/api/v1/alerts/clear");
  },
};

export const analyticsApi = {
  async monthlyTasks(): Promise<MonthlyTaskMetric[]> {
    const res = await apiClient.get<MonthlyTaskMetric[]>("/analytics/monthly-tasks");
    return res.data;
  },
};
