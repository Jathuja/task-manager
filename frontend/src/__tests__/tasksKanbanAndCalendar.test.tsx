import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi, type Mocked } from "vitest";
import AddTaskModal from "../AddTaskModal";
import KanbanBoard from "../KanbanBoard";
import { milestonesApi, projectsApi, tasksApi } from "../api/services";
import { ToastProvider } from "../context/ToastContext";
import { Milestone, Project, Task } from "../types";

vi.mock("../api/services", () => ({
  projectsApi: {
    list: vi.fn(),
  },
  milestonesApi: {
    list: vi.fn(),
  },
  tasksApi: {
    create: vi.fn(),
    update: vi.fn(),
    reorder: vi.fn(),
  },
}));

const mockedProjectsApi = projectsApi as Mocked<typeof projectsApi>;
const mockedMilestonesApi = milestonesApi as Mocked<typeof milestonesApi>;
const mockedTasksApi = tasksApi as Mocked<typeof tasksApi>;

const sampleProjects: Project[] = [
  {
    id: "p1",
    name: "Alpha",
    status: "in-progress",
    priority: "high",
    tags: [],
    owner_id: "alice",
    created_at: "2026-01-01",
  },
  {
    id: "p2",
    name: "Beta",
    status: "planning",
    priority: "medium",
    tags: [],
    owner_id: "alice",
    created_at: "2026-01-02",
  },
];

describe("AddTaskModal & KanbanBoard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedProjectsApi.list.mockResolvedValue(sampleProjects);
  });

  test("AddTaskModal resets milestoneId when switching projects and guards against stale milestone responses", async () => {
    let resolveP1!: (value: Milestone[]) => void;
    const p1Promise = new Promise<Milestone[]>((res) => {
      resolveP1 = res;
    });

    mockedMilestonesApi.list.mockImplementation((pid?: string) => {
      if (pid === "p1") return p1Promise;
      if (pid === "p2") {
        return Promise.resolve([
          {
            id: "m2",
            name: "Beta Milestone",
            status: "Pending",
            project_id: "p2",
            created_at: "2026-01-02",
          },
        ]);
      }
      return Promise.resolve([]);
    });

    mockedTasksApi.create.mockResolvedValue({
      id: 99,
      title: "New Task",
      status: "todo",
      priority: "medium",
      order: 0,
    });

    const onTaskAdded = vi.fn();
    const onClose = vi.fn();

    render(
      <ToastProvider>
        <AddTaskModal open={true} onClose={onClose} onTaskAdded={onTaskAdded} />
      </ToastProvider>
    );

    const projectSelect = await screen.findByLabelText(/project/i);
    // Wait for initial options
    await screen.findByRole("option", { name: "Alpha" });

    // Trigger slow p1 load, then quickly switch to p2
    fireEvent.change(projectSelect, { target: { value: "p1" } });
    fireEvent.change(projectSelect, { target: { value: "p2" } });

    expect(await screen.findByRole("option", { name: "Beta Milestone" })).toBeInTheDocument();

    // Now resolve stale p1 request — Beta Milestone must remain, NOT Alpha Milestone!
    resolveP1([
      {
        id: "m1",
        name: "Stale Alpha Milestone",
        status: "Pending",
        project_id: "p1",
        created_at: "2026-01-01",
      },
    ]);

    await waitFor(() => {
      expect(screen.queryByRole("option", { name: "Stale Alpha Milestone" })).not.toBeInTheDocument();
    });

    // Select Beta Milestone, then switch to Independent -> milestone_id must send null
    fireEvent.change(screen.getByLabelText(/milestone/i), { target: { value: "m2" } });
    fireEvent.change(projectSelect, { target: { value: "" } });
    fireEvent.change(screen.getByLabelText(/task title/i), { target: { value: "Solo Task" } });
    fireEvent.click(screen.getByRole("button", { name: /create task/i }));

    await waitFor(() => {
      expect(mockedTasksApi.create).toHaveBeenCalledWith(
        expect.objectContaining({
          title: "Solo Task",
          project_id: null,
          milestone_id: null,
        })
      );
    });
  });

  test("KanbanBoard renders both string and numeric task IDs across columns", () => {
    const sampleTasks: Task[] = [
      { id: "uuid-task-1", title: "String ID Task", status: "todo", priority: "high", order: 0 },
      { id: 102, title: "Numeric ID Task", status: "in-progress", priority: "low", order: 0 },
      { id: 103, title: "Completed Task", status: "done", priority: "medium", order: 0 },
    ];

    render(
      <ToastProvider>
        <KanbanBoard
          tasks={sampleTasks}
          projects={sampleProjects}
          setTasks={vi.fn()}
          fetchTasks={vi.fn()}
          onEditTask={vi.fn()}
        />
      </ToastProvider>
    );

    expect(screen.getByText("String ID Task")).toBeInTheDocument();
    expect(screen.getByText("Numeric ID Task")).toBeInTheDocument();
    expect(screen.getByText("Completed Task")).toBeInTheDocument();
  });
});
