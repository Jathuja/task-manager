import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthContext } from "../AuthContext";
import Dashboard from "../Dashboard";
import ProjectDetailsPage from "../ProjectDetailsPage";
import TrackingPage from "../TrackingPage";
import {
  activityApi,
  analyticsApi,
  milestonesApi,
  projectsApi,
  tasksApi,
} from "../api/services";
import { ToastProvider } from "../context/ToastContext";

jest.mock("../api/services", () => ({
  projectsApi: {
    list: jest.fn(),
    getById: jest.fn(),
  },
  tasksApi: {
    list: jest.fn(),
    remove: jest.fn(),
    update: jest.fn(),
    progress: jest.fn(),
  },
  milestonesApi: {
    list: jest.fn(),
    create: jest.fn(),
    update: jest.fn(),
    remove: jest.fn(),
  },
  activityApi: {
    list: jest.fn(),
  },
  analyticsApi: {
    monthlyTasks: jest.fn(),
  },
}));

const mockedProjectsApi = projectsApi as jest.Mocked<typeof projectsApi>;
const mockedTasksApi = tasksApi as jest.Mocked<typeof tasksApi>;
const mockedMilestonesApi = milestonesApi as jest.Mocked<typeof milestonesApi>;
const mockedActivityApi = activityApi as jest.Mocked<typeof activityApi>;
const mockedAnalyticsApi = analyticsApi as jest.Mocked<typeof analyticsApi>;

function renderAuthed(ui: React.ReactElement, initialEntries = ["/"]) {
  return render(
    <ToastProvider>
      <AuthContext.Provider
        value={{
          user: { id: "u1", username: "alice", email: "alice@example.com", full_name: "Alice" },
          loading: false,
          sessionMessage: null,
          clearSessionMessage: jest.fn(),
          loginWithToken: jest.fn(),
          refreshUser: jest.fn(),
          updateLocalUser: jest.fn(),
          logout: jest.fn(),
        }}
      >
        <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
      </AuthContext.Provider>
    </ToastProvider>
  );
}

describe("Projects, Milestones, Tracking, and Dashboard", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("Dashboard fetches monthly analytics and confirms task deletion with ConfirmDialog", async () => {
    mockedTasksApi.list.mockResolvedValue([
      { id: 1, title: "Ship MVP", status: "todo", priority: "high", order: 0 },
    ]);
    mockedProjectsApi.list.mockResolvedValue([]);
    mockedAnalyticsApi.monthlyTasks.mockResolvedValue([
      { name: "Nov", task: 2, month: 11, year: 2026 },
      { name: "Dec", task: 4, month: 12, year: 2026 },
    ]);
    mockedTasksApi.remove.mockResolvedValue(undefined);

    renderAuthed(<Dashboard />);

    expect(await screen.findByText("Ship MVP")).toBeInTheDocument();
    expect(mockedAnalyticsApi.monthlyTasks).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /delete task ship mvp/i }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));

    await waitFor(() => {
      expect(mockedTasksApi.remove).toHaveBeenCalledWith(1);
    });
  });

  test("ProjectDetailsPage loads project via getById and supports milestone creation and deletion", async () => {
    mockedProjectsApi.getById.mockResolvedValue({
      id: "p1",
      name: "Core Platform",
      description: "API & Web",
      status: "in-progress",
      priority: "high",
      tags: ["core"],
      owner_id: "alice",
      created_at: "2026-01-01",
    });
    mockedTasksApi.list.mockResolvedValue([]);
    mockedMilestonesApi.list.mockResolvedValue([
      {
        id: "m1",
        name: "Beta Release",
        status: "In Progress",
        project_id: "p1",
        created_at: "2026-01-01",
      },
    ]);
    mockedActivityApi.list.mockResolvedValue([]);
    mockedMilestonesApi.remove.mockResolvedValue(undefined);

    renderAuthed(
      <Routes>
        <Route path="/projects/:id" element={<ProjectDetailsPage />} />
      </Routes>,
      ["/projects/p1"]
    );

    expect(await screen.findByRole("heading", { name: "Core Platform" })).toBeInTheDocument();
    expect(mockedProjectsApi.getById).toHaveBeenCalledWith("p1");

    fireEvent.click(screen.getByRole("button", { name: /^milestones$/i }));
    expect(await screen.findByText("Beta Release")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /delete milestone beta release/i }));
    fireEvent.click(await screen.findByRole("button", { name: /delete milestone/i }));

    await waitFor(() => {
      expect(mockedMilestonesApi.remove).toHaveBeenCalledWith("m1");
    });
  });

  test("TrackingPage renders real milestones and separates overdue vs high-priority open tasks", async () => {
    mockedTasksApi.list.mockResolvedValue([
      {
        id: 1,
        title: "Late Task",
        status: "todo",
        priority: "low",
        due_date: "2000-01-01",
        order: 0,
      },
      {
        id: 2,
        title: "Urgent Future Task",
        status: "in-progress",
        priority: "high",
        due_date: "2099-12-31",
        order: 0,
      },
    ]);
    mockedProjectsApi.list.mockResolvedValue([]);
    mockedMilestonesApi.list.mockResolvedValue([
      {
        id: "m10",
        name: "Real API Milestone",
        status: "Completed",
        project_id: "p1",
        created_at: "2026-01-01",
      },
    ]);

    renderAuthed(<TrackingPage />);

    expect(await screen.findByText("Late Task")).toBeInTheDocument();
    expect(screen.getByText("Urgent Future Task")).toBeInTheDocument();
    expect(screen.getByText("Real API Milestone")).toBeInTheDocument();
    expect(screen.getByText(/overdue tasks \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/high-priority open \(1\)/i)).toBeInTheDocument();
  });
});
