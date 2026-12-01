import React, { useCallback, useEffect, useState } from "react";
import { Alert, Dialog, DialogContent, DialogTitle, IconButton } from "@mui/material";
import {
  ArrowLeft,
  Calendar,
  Edit2,
  ListTodo,
  Milestone as MilestoneIcon,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import AddTaskModal from "./AddTaskModal";
import Sidebar from "./Sidebar";
import { activityApi, milestonesApi, projectsApi, tasksApi } from "./api/services";
import ConfirmDialog from "./components/ConfirmDialog";
import PageHeader from "./components/PageHeader";
import { useToast } from "./context/ToastContext";
import { ActivityLog, Milestone, Project, Task } from "./types";
import { formatDisplayDate, formatRelativeTime } from "./utils/date";
import { extractErrorMessage } from "./utils/errors";

export default function ProjectDetailsPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { showSuccess, showError } = useToast();

  const [project, setProject] = useState<Project | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [milestones, setMilestones] = useState<Milestone[]>([]);
  const [activities, setActivities] = useState<ActivityLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [notFoundError, setNotFoundError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<"overview" | "tasks" | "milestones" | "activity">(
    "overview"
  );

  // Task Modal
  const [isTaskModalOpen, setIsTaskModalOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<Task | null>(null);

  // Milestone Modal (Create + Edit)
  const [isMilestoneModalOpen, setIsMilestoneModalOpen] = useState(false);
  const [editingMilestone, setEditingMilestone] = useState<Milestone | null>(null);
  const [mName, setMName] = useState("");
  const [mDueDate, setMDueDate] = useState("");
  const [mStatus, setMStatus] = useState("Pending");
  const [savingMilestone, setSavingMilestone] = useState(false);
  const [milestoneError, setMilestoneError] = useState<string | null>(null);

  const [deleteMilestoneTarget, setDeleteMilestoneTarget] = useState<Milestone | null>(null);
  const [deletingMilestone, setDeletingMilestone] = useState(false);

  const [deleteTaskTarget, setDeleteTaskTarget] = useState<Task | null>(null);
  const [deletingTask, setDeletingTask] = useState(false);

  const fetchData = useCallback(async () => {
    if (!id) return;
    setNotFoundError(null);
    try {
      const [proj, taskList, milestoneList, activityList] = await Promise.all([
        projectsApi.getById(id),
        tasksApi.list(id),
        milestonesApi.list(id),
        activityApi.list({ project_id: id }),
      ]);
      setProject(proj);
      setTasks(taskList);
      setMilestones(milestoneList);
      setActivities(activityList);
    } catch (err) {
      setNotFoundError(extractErrorMessage(err, "Project could not be loaded."));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  const openCreateMilestone = () => {
    setEditingMilestone(null);
    setMName("");
    setMDueDate("");
    setMStatus("Pending");
    setMilestoneError(null);
    setIsMilestoneModalOpen(true);
  };

  const openEditMilestone = (m: Milestone) => {
    setEditingMilestone(m);
    setMName(m.name);
    setMDueDate(m.due_date || "");
    setMStatus(m.status || "Pending");
    setMilestoneError(null);
    setIsMilestoneModalOpen(true);
  };

  const handleSaveMilestone = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id) return;
    if (!mName.trim()) {
      setMilestoneError("Milestone title is required.");
      return;
    }
    setSavingMilestone(true);
    setMilestoneError(null);
    try {
      if (editingMilestone) {
        await milestonesApi.update(editingMilestone.id, {
          name: mName.trim(),
          due_date: mDueDate || null,
          status: mStatus,
        });
        showSuccess("Milestone updated.");
      } else {
        await milestonesApi.create({
          name: mName.trim(),
          due_date: mDueDate || null,
          status: mStatus,
          project_id: id,
        });
        showSuccess("Milestone created.");
      }
      setIsMilestoneModalOpen(false);
      await fetchData();
    } catch (err) {
      setMilestoneError(extractErrorMessage(err, "Failed to save milestone."));
    } finally {
      setSavingMilestone(false);
    }
  };

  const handleConfirmDeleteMilestone = async () => {
    if (!deleteMilestoneTarget) return;
    setDeletingMilestone(true);
    try {
      await milestonesApi.remove(deleteMilestoneTarget.id);
      showSuccess("Milestone deleted and linked tasks detached.");
      setDeleteMilestoneTarget(null);
      await fetchData();
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to delete milestone."));
    } finally {
      setDeletingMilestone(false);
    }
  };

  const handleConfirmDeleteTask = async () => {
    if (!deleteTaskTarget) return;
    setDeletingTask(true);
    try {
      await tasksApi.remove(deleteTaskTarget.id);
      showSuccess("Task deleted.");
      setDeleteTaskTarget(null);
      await fetchData();
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to delete task."));
    } finally {
      setDeletingTask(false);
    }
  };

  const completedTasks = tasks.filter((t) => t.status === "done").length;
  const progressPct = tasks.length > 0 ? Math.round((completedTasks / tasks.length) * 100) : 0;

  return (
    <div className="flex h-screen bg-gray-50 overflow-hidden relative">
      <Sidebar
        onAddTask={() => {
          setEditingTask(null);
          setIsTaskModalOpen(true);
        }}
      />

      <main className="flex-1 flex flex-col p-4 sm:p-6 lg:p-8 overflow-y-auto">
        <PageHeader
          title={project?.name || "Project Details"}
          subtitle={project?.description || undefined}
          leftSlot={
            <button
              type="button"
              onClick={() => navigate("/projects")}
              aria-label="Back to Projects"
              className="p-2 bg-white rounded-full shadow-xs text-indigo-600 hover:bg-gray-50 border border-gray-100"
            >
              <ArrowLeft size={20} />
            </button>
          }
        />

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-indigo-600 font-bold">
            Loading project...
          </div>
        ) : notFoundError || !project ? (
          <div className="bg-white rounded-3xl p-10 text-center border border-gray-100">
            <p className="text-red-600 font-bold mb-4">{notFoundError || "Project not found."}</p>
            <button
              type="button"
              onClick={() => navigate("/projects")}
              className="px-5 py-2 bg-indigo-600 text-white rounded-xl text-sm font-bold"
            >
              Back to Projects
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-6">
            {/* Tabs & Actions */}
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="bg-white p-1.5 rounded-2xl border border-gray-200 flex flex-wrap gap-1">
                {(["overview", "tasks", "milestones", "activity"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setActiveTab(tab)}
                    className={`px-4 py-2 rounded-xl text-sm font-bold capitalize transition-colors ${
                      activeTab === tab
                        ? "bg-indigo-600 text-white"
                        : "text-gray-600 hover:bg-gray-100"
                    }`}
                  >
                    {tab}
                  </button>
                ))}
              </div>

              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={openCreateMilestone}
                  className="flex items-center gap-1.5 px-4 py-2 bg-white border border-gray-200 text-gray-700 rounded-xl text-sm font-bold hover:bg-gray-50"
                >
                  <Plus size={16} aria-hidden="true" />
                  Add Milestone
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEditingTask(null);
                    setIsTaskModalOpen(true);
                  }}
                  className="flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white rounded-xl text-sm font-bold hover:bg-indigo-700"
                >
                  <Plus size={16} aria-hidden="true" />
                  Add Task
                </button>
              </div>
            </div>

            {activeTab === "overview" && (
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                <div className="lg:col-span-2 bg-white rounded-3xl p-6 border border-gray-100 shadow-xs">
                  <h2 className="text-lg font-bold text-gray-900 mb-4">Project Progress</h2>
                  <div className="flex items-center justify-between text-sm font-bold text-gray-600 mb-2">
                    <span>
                      {completedTasks} of {tasks.length} tasks completed
                    </span>
                    <span className="text-indigo-600">{progressPct}%</span>
                  </div>
                  <div className="w-full h-3 bg-gray-100 rounded-full overflow-hidden mb-6">
                    <div
                      className="h-full bg-indigo-600 transition-all duration-300"
                      style={{ width: `${progressPct}%` }}
                    />
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
                    <div className="p-4 bg-gray-50 rounded-2xl">
                      <p className="text-xs font-bold text-gray-500 uppercase">Status</p>
                      <p className="text-sm font-extrabold text-gray-900 mt-1 capitalize">
                        {project.status.replace("-", " ")}
                      </p>
                    </div>
                    <div className="p-4 bg-gray-50 rounded-2xl">
                      <p className="text-xs font-bold text-gray-500 uppercase">Priority</p>
                      <p className="text-sm font-extrabold text-gray-900 mt-1 capitalize">
                        {project.priority}
                      </p>
                    </div>
                    <div className="p-4 bg-gray-50 rounded-2xl">
                      <p className="text-xs font-bold text-gray-500 uppercase">Due Date</p>
                      <p className="text-sm font-extrabold text-gray-900 mt-1">
                        {project.due_date ? formatDisplayDate(project.due_date) : "Unset"}
                      </p>
                    </div>
                  </div>
                </div>

                <div className="bg-white rounded-3xl p-6 border border-gray-100 shadow-xs">
                  <h2 className="text-lg font-bold text-gray-900 mb-4">Recent Activity</h2>
                  {activities.length === 0 ? (
                    <p className="text-sm text-gray-500">No activity logged yet.</p>
                  ) : (
                    <ul className="flex flex-col gap-3">
                      {activities.slice(0, 6).map((act) => (
                        <li key={act.id} className="text-sm border-l-2 border-indigo-200 pl-3">
                          <p className="font-bold text-gray-800">{act.action}</p>
                          <p className="text-xs text-gray-600">{act.description}</p>
                          <span className="text-[11px] text-gray-400">
                            {formatRelativeTime(act.created_at)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}

            {activeTab === "tasks" && (
              <div className="bg-white rounded-3xl p-6 border border-gray-100 shadow-xs">
                <h2 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
                  <ListTodo size={20} className="text-indigo-600" aria-hidden="true" />
                  Project Tasks ({tasks.length})
                </h2>
                {tasks.length === 0 ? (
                  <p className="text-sm text-gray-500 py-8 text-center">
                    No tasks in this project yet.
                  </p>
                ) : (
                  <div className="flex flex-col gap-3">
                    {tasks.map((task) => {
                      const ms = milestones.find((m) => m.id === task.milestone_id);
                      return (
                        <div
                          key={String(task.id)}
                          className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-2xl border border-gray-100 hover:bg-gray-50"
                        >
                          <div>
                            <p className="font-bold text-gray-900">{task.title}</p>
                            <div className="flex flex-wrap items-center gap-2 mt-1">
                              <span className="text-xs font-bold px-2 py-0.5 rounded bg-gray-100 text-gray-700 uppercase">
                                {task.status.replace("-", " ")}
                              </span>
                              {ms && (
                                <span className="text-xs font-bold px-2 py-0.5 rounded bg-purple-50 text-purple-700">
                                  Milestone: {ms.name}
                                </span>
                              )}
                              {task.due_date && (
                                <span className="text-xs text-gray-500 flex items-center gap-1">
                                  <Calendar size={12} aria-hidden="true" />
                                  {formatDisplayDate(task.due_date)}
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingTask(task);
                                setIsTaskModalOpen(true);
                              }}
                              aria-label={`Edit task ${task.title}`}
                              className="p-2 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-full"
                            >
                              <Edit2 size={15} />
                            </button>
                            <button
                              type="button"
                              onClick={() => setDeleteTaskTarget(task)}
                              aria-label={`Delete task ${task.title}`}
                              className="p-2 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded-full"
                            >
                              <Trash2 size={15} />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {activeTab === "milestones" && (
              <div className="bg-white rounded-3xl p-6 border border-gray-100 shadow-xs">
                <div className="flex justify-between items-center mb-4">
                  <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2">
                    <MilestoneIcon size={20} className="text-purple-600" aria-hidden="true" />
                    Milestones ({milestones.length})
                  </h2>
                </div>
                {milestones.length === 0 ? (
                  <p className="text-sm text-gray-500 py-8 text-center">
                    No milestones yet. Create one to group project deliverables.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {milestones.map((m) => {
                      const linkedTasks = tasks.filter((t) => t.milestone_id === m.id);
                      const doneLinked = linkedTasks.filter((t) => t.status === "done").length;
                      return (
                        <div
                          key={m.id}
                          className="p-5 rounded-2xl border border-gray-200 flex flex-col justify-between gap-3"
                        >
                          <div>
                            <div className="flex justify-between items-start gap-2">
                              <h3 className="font-bold text-gray-900">{m.name}</h3>
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => openEditMilestone(m)}
                                  aria-label={`Edit milestone ${m.name}`}
                                  className="p-1.5 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-lg"
                                >
                                  <Edit2 size={14} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setDeleteMilestoneTarget(m)}
                                  aria-label={`Delete milestone ${m.name}`}
                                  className="p-1.5 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded-lg"
                                >
                                  <Trash2 size={14} />
                                </button>
                              </div>
                            </div>
                          </div>
                          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-gray-100 text-xs font-bold">
                            <span className="px-2.5 py-0.5 rounded bg-purple-50 text-purple-700">
                              {m.status}
                            </span>
                            <span className="text-gray-500">
                              {doneLinked}/{linkedTasks.length} tasks done
                            </span>
                            {m.due_date && (
                              <span className="text-gray-500">{formatDisplayDate(m.due_date)}</span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {activeTab === "activity" && (
              <div className="bg-white rounded-3xl p-6 border border-gray-100 shadow-xs">
                <h2 className="text-lg font-bold text-gray-900 mb-4">Project Activity Log</h2>
                {activities.length === 0 ? (
                  <p className="text-sm text-gray-500 py-8 text-center">No activity logged yet.</p>
                ) : (
                  <ul className="divide-y divide-gray-100">
                    {activities.map((act) => (
                      <li key={act.id} className="py-3 flex justify-between items-start gap-4">
                        <div>
                          <p className="font-bold text-sm text-gray-900">{act.action}</p>
                          <p className="text-xs text-gray-600">{act.description}</p>
                        </div>
                        <span className="text-xs text-gray-400 whitespace-nowrap">
                          {formatRelativeTime(act.created_at)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        )}
      </main>

      <AddTaskModal
        open={isTaskModalOpen}
        onClose={() => {
          setIsTaskModalOpen(false);
          setEditingTask(null);
        }}
        onTaskAdded={fetchData}
        editingTask={editingTask}
        defaultProjectId={id}
      />

      <Dialog
        open={isMilestoneModalOpen}
        onClose={savingMilestone ? undefined : () => setIsMilestoneModalOpen(false)}
        maxWidth="sm"
        fullWidth
        aria-labelledby="milestone-dialog-title"
        PaperProps={{ sx: { borderRadius: "24px", p: 1 } }}
      >
        <DialogTitle
          id="milestone-dialog-title"
          sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontWeight: 800 }}
        >
          <span>{editingMilestone ? "Edit Milestone" : "Create Milestone"}</span>
          <IconButton
            onClick={() => setIsMilestoneModalOpen(false)}
            disabled={savingMilestone}
            aria-label="Close milestone dialog"
            size="small"
          >
            <X size={20} />
          </IconButton>
        </DialogTitle>
        <DialogContent>
          {milestoneError && (
            <Alert severity="error" onClose={() => setMilestoneError(null)} sx={{ mb: 2, borderRadius: "12px" }}>
              {milestoneError}
            </Alert>
          )}
          <form onSubmit={handleSaveMilestone} className="flex flex-col gap-4 mt-1">
            <div>
              <label htmlFor="ms-title-input" className="block text-sm font-bold text-gray-700 mb-1">
                Milestone Title *
              </label>
              <input
                id="ms-title-input"
                type="text"
                required
                value={mName}
                onChange={(e) => setMName(e.target.value)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="ms-status-select" className="block text-sm font-bold text-gray-700 mb-1">
                  Status
                </label>
                <select
                  id="ms-status-select"
                  value={mStatus}
                  onChange={(e) => setMStatus(e.target.value)}
                  className="w-full px-3 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-indigo-500"
                >
                  <option value="Pending">Pending</option>
                  <option value="In Progress">In Progress</option>
                  <option value="Completed">Completed</option>
                </select>
              </div>
              <div>
                <label htmlFor="ms-due-input" className="block text-sm font-bold text-gray-700 mb-1">
                  Due Date
                </label>
                <input
                  id="ms-due-input"
                  type="date"
                  value={mDueDate}
                  onChange={(e) => setMDueDate(e.target.value)}
                  className="w-full px-3 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
            </div>
            <div className="flex justify-end gap-3 pt-3 border-t border-gray-100">
              <button
                type="button"
                onClick={() => setIsMilestoneModalOpen(false)}
                disabled={savingMilestone}
                className="px-4 py-2 rounded-xl text-sm font-bold text-gray-600 hover:bg-gray-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingMilestone}
                className="px-5 py-2 rounded-xl text-sm font-bold bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {savingMilestone ? "Saving..." : editingMilestone ? "Save Milestone" : "Create Milestone"}
              </button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteMilestoneTarget)}
        title="Delete Milestone"
        description={`Delete milestone "${deleteMilestoneTarget?.name || ""}"? Tasks linked to it will stay in the project with no milestone assigned.`}
        confirmLabel="Delete Milestone"
        loading={deletingMilestone}
        onConfirm={() => void handleConfirmDeleteMilestone()}
        onCancel={() => setDeleteMilestoneTarget(null)}
      />

      <ConfirmDialog
        open={Boolean(deleteTaskTarget)}
        title="Delete Task"
        description={`Delete task "${deleteTaskTarget?.title || ""}"?`}
        confirmLabel="Delete"
        loading={deletingTask}
        onConfirm={() => void handleConfirmDeleteTask()}
        onCancel={() => setDeleteTaskTarget(null)}
      />
    </div>
  );
}
