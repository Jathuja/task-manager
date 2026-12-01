export type TaskStatus = "todo" | "in-progress" | "done";
export type TaskPriority = "low" | "medium" | "high";
export type ProjectStatus = "planning" | "in-progress" | "completed" | "on-hold";
export type MilestoneStatus = "Pending" | "In Progress" | "Completed";

export interface User {
  id: string;
  username: string;
  email: string;
  full_name?: string | null;
  role?: string | null;
  department?: string | null;
  profile_picture_url?: string | null;
  auth_provider?: "local" | "google" | "local+google" | string;
  email_verified?: boolean;
  legacy_unverified?: boolean;
  pending_email?: string | null;
  created_at?: string;
}

export interface UserUpdatePayload {
  email?: string;
  full_name?: string | null;
  role?: string | null;
  department?: string | null;
  profile_picture_url?: string | null;
  old_password?: string;
  password?: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in?: number;
  refresh_token?: string;
}

export interface GoogleAuthStatus {
  configured: boolean;
  client_id?: string | null;
}

export interface Project {
  id: string;
  name: string;
  description?: string | null;
  status: ProjectStatus | string;
  priority: TaskPriority | string;
  due_date?: string | null;
  tags: string[];
  owner_id: string;
  created_at: string;
  updated_at?: string | null;
}

export interface ProjectPayload {
  name: string;
  description?: string;
  status: ProjectStatus | string;
  priority: TaskPriority | string;
  due_date?: string | null;
  tags?: string[];
}

export interface Milestone {
  id: string;
  name: string;
  due_date?: string | null;
  status: MilestoneStatus | string;
  project_id: string;
  created_at: string;
}

export interface MilestonePayload {
  name: string;
  due_date?: string | null;
  status?: MilestoneStatus | string;
  project_id: string;
}

export interface Task {
  id: string | number;
  title: string;
  description?: string | null;
  status: TaskStatus;
  priority: TaskPriority;
  category?: string | null;
  due_date?: string | null;
  project_id?: string | null;
  milestone_id?: string | null;
  order: number;
  user_id?: string;
  created_at?: string;
  updated_at?: string | null;
}

export interface TaskPayload {
  id?: string | number;
  title: string;
  description?: string | null;
  status?: TaskStatus;
  priority?: TaskPriority;
  category?: string | null;
  due_date?: string | null;
  project_id?: string | null;
  milestone_id?: string | null;
  order?: number;
}

export interface TaskReorderItem {
  id: string | number;
  order: number;
  status?: TaskStatus;
}

export interface TaskProgressStat {
  _id: TaskStatus | string;
  total: number;
  completed: number;
}

export interface ActivityLog {
  id: string;
  action: string;
  description: string;
  user_id: string;
  project_id?: string | null;
  created_at: string;
}

export interface AlertItem {
  id: string;
  alert_id?: string;
  user_id?: string;
  title: string;
  message: string;
  type: "overdue" | "approaching" | "task_update" | "info" | "warning" | string;
  is_read: boolean;
  created_at: string;
  task_id?: string | number | null;
}

export interface MonthlyTaskMetric {
  name: string;
  task: number;
  month: number;
  year: number;
}
