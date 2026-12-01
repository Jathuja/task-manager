import React, { useCallback, useEffect, useState } from "react";
import { Clock, Edit2, Loader2, Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import AddTaskModal from "./AddTaskModal";
import Sidebar from "./Sidebar";
import { projectsApi, tasksApi } from "./api/services";
import ConfirmDialog from "./components/ConfirmDialog";
import PageHeader from "./components/PageHeader";
import { useToast } from "./context/ToastContext";
import { Project, Task } from "./types";
import { formatDisplayDate } from "./utils/date";
import { extractErrorMessage } from "./utils/errors";

export default function MyTasksPage() {
  const { showSuccess, showError } = useToast();

  const [tasks, setTasks] = useState<Task[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);

  const [searchQuery, setSearchQuery] = useState("");
  const [filterType, setFilterType] = useState("all");
  const [filterProject, setFilterProject] = useState("all");
  const [filterStatus, setFilterStatus] = useState("all");
  const [filterPriority, setFilterPriority] = useState("all");
  const [filterModule, setFilterModule] = useState("all");

  const [showTaskModal, setShowTaskModal] = useState(false);
  const [editingTask, setEditingTask] = useState<Task | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Task | null>(null);
  const [deleting, setDeleting] = useState(false);

  const fetchData = useCallback(async () => {
    try {
      const [taskList, projectList] = await Promise.all([tasksApi.list(), projectsApi.list()]);
      setTasks(taskList);
      setProjects(projectList);
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to load tasks."));
    } finally {
      setLoading(false);
    }
  }, [showError]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await tasksApi.remove(deleteTarget.id);
      setTasks((prev) => prev.filter((t) => String(t.id) !== String(deleteTarget.id)));
      showSuccess("Task deleted.");
      setDeleteTarget(null);
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to delete task."));
    } finally {
      setDeleting(false);
    }
  };

  const filteredTasks = tasks.filter((t) => {
    if (searchQuery && !t.title.toLowerCase().includes(searchQuery.toLowerCase())) return false;
    if (filterType === "independent" && t.project_id) return false;
    if (filterType === "project" && !t.project_id) return false;
    if (filterProject !== "all" && t.project_id !== filterProject) return false;
    if (filterStatus !== "all" && t.status !== filterStatus) return false;
    if (filterPriority !== "all" && t.priority !== filterPriority) return false;
    if (filterModule !== "all" && (t.category || "Uncategorized") !== filterModule) return false;
    return true;
  });

  return (
    <div className="flex h-screen bg-gray-50 overflow-hidden relative">
      <Sidebar
        onAddTask={() => {
          setEditingTask(null);
          setShowTaskModal(true);
        }}
      />

      <main className="flex-1 flex flex-col p-4 sm:p-6 lg:p-8 overflow-y-auto">
        <PageHeader
          title="My Tasks"
          subtitle="Manage all independent and project-linked tasks"
          searchValue={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Search tasks..."
          rightSlot={
            <button
              type="button"
              onClick={() => {
                setEditingTask(null);
                setShowTaskModal(true);
              }}
              className="flex items-center gap-1.5 px-4 py-2.5 bg-indigo-600 text-white rounded-xl text-sm font-bold hover:bg-indigo-700 transition-colors shadow-sm"
            >
              <Plus size={16} aria-hidden="true" />
              Add Task
            </button>
          }
        />

        {/* Smart Filters Bar */}
        <div className="bg-white rounded-3xl shadow-xs border border-gray-100 p-4 sm:p-5 mb-6 flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-sm font-bold text-gray-700 mr-1">
            <SlidersHorizontal size={18} className="text-indigo-500" aria-hidden="true" />
            <span>Filters:</span>
          </div>

          <select
            aria-label="Filter by task type"
            value={filterType}
            onChange={(e) => setFilterType(e.target.value)}
            className="bg-gray-50 border border-gray-200 text-sm font-bold text-gray-700 px-3 py-2 rounded-xl outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="all">Type: All</option>
            <option value="independent">Independent Tasks</option>
            <option value="project">Project Tasks</option>
          </select>

          <select
            aria-label="Filter by project"
            value={filterProject}
            onChange={(e) => setFilterProject(e.target.value)}
            className="bg-gray-50 border border-gray-200 text-sm font-bold text-gray-700 px-3 py-2 rounded-xl outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="all">Project: All</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by status"
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="bg-gray-50 border border-gray-200 text-sm font-bold text-gray-700 px-3 py-2 rounded-xl outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="all">Status: All</option>
            <option value="todo">To Do</option>
            <option value="in-progress">In Progress</option>
            <option value="done">Done</option>
          </select>

          <select
            aria-label="Filter by priority"
            value={filterPriority}
            onChange={(e) => setFilterPriority(e.target.value)}
            className="bg-gray-50 border border-gray-200 text-sm font-bold text-gray-700 px-3 py-2 rounded-xl outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="all">Priority: All</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>

          <select
            aria-label="Filter by module"
            value={filterModule}
            onChange={(e) => setFilterModule(e.target.value)}
            className="bg-gray-50 border border-gray-200 text-sm font-bold text-gray-700 px-3 py-2 rounded-xl outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="all">Module: All</option>
            <option value="Frontend">Frontend</option>
            <option value="Backend">Backend</option>
            <option value="Design">Design</option>
            <option value="DevOps">DevOps</option>
            <option value="Marketing">Marketing</option>
            <option value="Research">Research</option>
            <option value="Uncategorized">Uncategorized</option>
          </select>
        </div>

        {/* Task List */}
        <div className="bg-white rounded-3xl p-6 shadow-xs border border-gray-100 flex-1 flex flex-col min-h-[300px]">
          <div className="flex justify-between items-center mb-6 shrink-0">
            <h2 className="text-lg font-bold text-gray-900">Tasks ({filteredTasks.length})</h2>
          </div>

          {loading ? (
            <div className="flex items-center justify-center h-48 text-indigo-600">
              <Loader2 className="animate-spin" size={32} aria-label="Loading tasks" />
            </div>
          ) : (
            <div className="flex flex-col gap-3 overflow-y-auto pr-1 flex-1">
              {filteredTasks.length === 0 ? (
                <div className="text-center py-10 text-gray-500 font-medium">
                  No tasks found matching your filters.
                </div>
              ) : (
                filteredTasks.map((task) => {
                  const proj = projects.find((p) => p.id === task.project_id);
                  return (
                    <div
                      key={String(task.id)}
                      className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-2xl hover:bg-gray-50 border border-gray-100 transition-colors group"
                    >
                      <div className="flex flex-wrap items-center gap-3 min-w-0">
                        <div
                          className={`w-3 h-3 rounded-full shrink-0 ${
                            task.priority === "high"
                              ? "bg-red-500"
                              : task.priority === "low"
                                ? "bg-emerald-500"
                                : "bg-amber-500"
                          }`}
                          title={`Priority: ${task.priority}`}
                        />
                        <span className="font-bold text-gray-900 truncate max-w-[260px]">
                          {task.title}
                        </span>
                        {proj ? (
                          <span className="text-[11px] font-bold px-2.5 py-0.5 bg-indigo-50 text-indigo-700 rounded-md">
                            {proj.name}
                          </span>
                        ) : (
                          <span className="text-[11px] font-bold px-2.5 py-0.5 bg-gray-100 text-gray-600 rounded-md">
                            Independent
                          </span>
                        )}
                        {task.category && task.category !== "Uncategorized" && (
                          <span className="text-[11px] font-bold px-2.5 py-0.5 bg-purple-50 text-purple-700 rounded-md">
                            {task.category}
                          </span>
                        )}
                      </div>

                      <div className="flex items-center gap-3">
                        <span className="text-xs font-extrabold px-3 py-1 bg-gray-100 text-gray-700 rounded-lg uppercase tracking-wider">
                          {task.status.replace("-", " ")}
                        </span>
                        {task.due_date && (
                          <div className="flex items-center gap-1.5 text-xs font-bold text-gray-500 bg-gray-50 px-2.5 py-1 rounded-md whitespace-nowrap">
                            <Clock size={12} strokeWidth={2.5} aria-hidden="true" />
                            <span>{formatDisplayDate(task.due_date)}</span>
                          </div>
                        )}
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingTask(task);
                              setShowTaskModal(true);
                            }}
                            aria-label={`Edit task ${task.title}`}
                            className="p-2 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-full transition-all"
                            title="Edit Task"
                          >
                            <Edit2 size={16} />
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(task)}
                            aria-label={`Delete task ${task.title}`}
                            className="p-2 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded-full transition-all"
                            title="Delete Task"
                          >
                            <Trash2 size={16} />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}
        </div>
      </main>

      <AddTaskModal
        open={showTaskModal}
        onClose={() => {
          setShowTaskModal(false);
          setEditingTask(null);
        }}
        onTaskAdded={fetchData}
        editingTask={editingTask}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete Task"
        description={`Are you sure you want to delete "${deleteTarget?.title || ""}"?`}
        confirmLabel="Delete"
        loading={deleting}
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
