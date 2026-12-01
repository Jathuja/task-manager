import React, { useCallback, useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, Circle, Clock, Edit2, Plus, Trash2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import {
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";
import AddTaskModal from "./AddTaskModal";
import { useAuth } from "./AuthContext";
import Sidebar from "./Sidebar";
import { analyticsApi, projectsApi, tasksApi } from "./api/services";
import ConfirmDialog from "./components/ConfirmDialog";
import PageHeader from "./components/PageHeader";
import { useToast } from "./context/ToastContext";
import { MonthlyTaskMetric, Project, Task } from "./types";
import { formatDisplayDate } from "./utils/date";
import { extractErrorMessage } from "./utils/errors";

const PIE_COLORS = ["#6366f1", "#10b981", "#f59e0b"];

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { showSuccess, showError } = useToast();

  const [tasks, setTasks] = useState<Task[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [monthlyData, setMonthlyData] = useState<MonthlyTaskMetric[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<Task | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Task | null>(null);
  const [deleting, setDeleting] = useState(false);

  const fetchDashboardData = useCallback(async () => {
    setErrorMsg(null);
    try {
      const [taskList, projectList, monthly] = await Promise.all([
        tasksApi.list(),
        projectsApi.list(),
        analyticsApi.monthlyTasks(),
      ]);
      setTasks(taskList);
      setProjects(projectList);
      setMonthlyData(monthly);
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, "Failed to load dashboard data."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchDashboardData();
  }, [fetchDashboardData]);

  const handleToggleDone = async (task: Task) => {
    const nextStatus = task.status === "done" ? "todo" : "done";
    try {
      const updated = await tasksApi.update(task.id, { status: nextStatus });
      setTasks((prev) => prev.map((t) => (String(t.id) === String(task.id) ? updated : t)));
    } catch (err) {
      showError(extractErrorMessage(err, "Could not update task status."));
    }
  };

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

  const completedCount = tasks.filter((t) => t.status === "done").length;
  const inProgressCount = tasks.filter((t) => t.status === "in-progress").length;
  const todoCount = tasks.filter((t) => t.status === "todo").length;

  const pieData = [
    { name: "To Do", value: todoCount },
    { name: "Done", value: completedCount },
    { name: "In Progress", value: inProgressCount },
  ].filter((item) => item.value > 0);

  const filteredRecentTasks = [...tasks]
    .sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""))
    .filter((t) => {
      if (!searchQuery.trim()) return true;
      const q = searchQuery.toLowerCase();
      return (
        t.title.toLowerCase().includes(q) ||
        (t.category || "").toLowerCase().includes(q)
      );
    })
    .slice(0, 6);

  return (
    <div className="flex h-screen bg-gray-50 overflow-hidden relative">
      <Sidebar
        onAddTask={() => {
          setEditingTask(null);
          setIsModalOpen(true);
        }}
      />

      <main className="flex-1 flex flex-col p-4 sm:p-6 lg:p-8 overflow-y-auto">
        <PageHeader
          title={`Hello, ${user?.full_name || user?.username || "User"}`}
          subtitle="Track your tasks, projects, and monthly completion velocity"
          searchValue={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Search recent tasks..."
          rightSlot={
            <button
              type="button"
              onClick={() => {
                setEditingTask(null);
                setIsModalOpen(true);
              }}
              className="flex items-center gap-1.5 px-4 py-2.5 bg-indigo-600 text-white rounded-xl text-sm font-bold hover:bg-indigo-700 transition-colors shadow-sm"
            >
              <Plus size={16} aria-hidden="true" />
              New Task
            </button>
          }
        />

        {errorMsg && (
          <div className="mb-6 p-4 bg-red-50 border border-red-200 text-red-700 rounded-2xl text-sm font-semibold">
            {errorMsg}
          </div>
        )}

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-indigo-600 font-bold">
            Loading dashboard metrics...
          </div>
        ) : (
          <div className="flex flex-col gap-6">
            {/* Summary Metrics */}
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
              <div className="bg-white p-5 rounded-2xl border border-gray-100 shadow-xs">
                <p className="text-xs font-bold text-gray-500 uppercase tracking-wider">Total Tasks</p>
                <p className="text-3xl font-extrabold text-gray-900 mt-2">{tasks.length}</p>
              </div>
              <div className="bg-white p-5 rounded-2xl border border-gray-100 shadow-xs">
                <p className="text-xs font-bold text-gray-500 uppercase tracking-wider">In Progress</p>
                <p className="text-3xl font-extrabold text-indigo-600 mt-2">{inProgressCount}</p>
              </div>
              <div className="bg-white p-5 rounded-2xl border border-gray-100 shadow-xs">
                <p className="text-xs font-bold text-gray-500 uppercase tracking-wider">Completed</p>
                <p className="text-3xl font-extrabold text-emerald-600 mt-2">{completedCount}</p>
              </div>
              <div className="bg-white p-5 rounded-2xl border border-gray-100 shadow-xs">
                <p className="text-xs font-bold text-gray-500 uppercase tracking-wider">Active Projects</p>
                <p className="text-3xl font-extrabold text-amber-600 mt-2">{projects.length}</p>
              </div>
            </div>

            {/* Charts */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="lg:col-span-2 bg-white p-6 rounded-3xl shadow-xs border border-gray-100 flex flex-col">
                <div className="flex justify-between items-center mb-4">
                  <h2 className="text-lg font-bold text-gray-900">Tasks Completed (Last 6 Months)</h2>
                </div>
                <div className="h-64 w-full">
                  {monthlyData.some((m) => m.task > 0) ? (
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={monthlyData} margin={{ top: 10, right: 20, left: -10, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E5E7EB" />
                        <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: "#6B7280", fontSize: 12 }} />
                        <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: "#9CA3AF", fontSize: 12 }} />
                        <RechartsTooltip
                          contentStyle={{
                            borderRadius: "12px",
                            border: "none",
                            boxShadow: "0 10px 25px -5px rgba(0,0,0,0.1)",
                          }}
                        />
                        <Line
                          type="monotone"
                          dataKey="task"
                          name="Completed"
                          stroke="#4f46e5"
                          strokeWidth={3}
                          dot={{ r: 4, fill: "#4f46e5" }}
                          activeDot={{ r: 6 }}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="h-full flex items-center justify-center text-sm text-gray-500 font-medium">
                      No completed tasks recorded in the last 6 months yet.
                    </div>
                  )}
                </div>
              </div>

              <div className="bg-white p-6 rounded-3xl shadow-xs border border-gray-100 flex flex-col">
                <h2 className="text-lg font-bold text-gray-900 mb-4">Status Breakdown</h2>
                <div className="h-64 w-full">
                  {pieData.length > 0 ? (
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={pieData}
                          dataKey="value"
                          nameKey="name"
                          cx="50%"
                          cy="50%"
                          innerRadius={52}
                          outerRadius={82}
                          paddingAngle={4}
                        >
                          {pieData.map((entry, idx) => (
                            <Cell key={entry.name} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                          ))}
                        </Pie>
                        <RechartsTooltip />
                      </PieChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="h-full flex items-center justify-center text-sm text-gray-500 font-medium">
                      Create a task to see status distribution.
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Recent Tasks */}
            <section className="bg-white rounded-3xl p-6 shadow-xs border border-gray-100">
              <div className="flex justify-between items-center mb-4">
                <h2 className="text-lg font-bold text-gray-900">Recent Tasks</h2>
                <button
                  type="button"
                  onClick={() => navigate("/my-tasks")}
                  className="flex items-center gap-1 text-sm font-bold text-indigo-600 hover:text-indigo-700"
                >
                  View all <ArrowRight size={16} aria-hidden="true" />
                </button>
              </div>

              {filteredRecentTasks.length === 0 ? (
                <div className="py-10 text-center text-gray-500 font-medium">
                  {searchQuery ? "No tasks match your search." : "No tasks yet. Click 'New Task' to add one."}
                </div>
              ) : (
                <div className="flex flex-col divide-y divide-gray-100">
                  {filteredRecentTasks.map((task) => {
                    const proj = projects.find((p) => p.id === task.project_id);
                    return (
                      <div
                        key={String(task.id)}
                        className="py-3.5 px-2 flex flex-wrap items-center justify-between gap-3 hover:bg-gray-50 rounded-xl transition-colors group"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <button
                            type="button"
                            onClick={() => void handleToggleDone(task)}
                            aria-label={
                              task.status === "done"
                                ? `Mark "${task.title}" as To Do`
                                : `Mark "${task.title}" as Done`
                            }
                            className="text-indigo-600 hover:scale-110 transition-transform focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded-full"
                          >
                            {task.status === "done" ? (
                              <CheckCircle2 size={20} className="text-emerald-600" />
                            ) : (
                              <Circle size={20} className="text-gray-400" />
                            )}
                          </button>
                          <div className="min-w-0">
                            <p
                              className={`font-bold text-sm truncate ${
                                task.status === "done" ? "line-through text-gray-400" : "text-gray-900"
                              }`}
                            >
                              {task.title}
                            </p>
                            <div className="flex flex-wrap items-center gap-2 mt-0.5">
                              {proj && (
                                <span className="text-[11px] font-bold text-indigo-600 bg-indigo-50 px-2 py-0.5 rounded">
                                  {proj.name}
                                </span>
                              )}
                              {task.due_date && (
                                <span className="text-[11px] font-semibold text-gray-500 flex items-center gap-1">
                                  <Clock size={11} aria-hidden="true" />
                                  {formatDisplayDate(task.due_date)}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-bold px-2.5 py-1 rounded-lg bg-gray-100 text-gray-700 uppercase">
                            {task.status.replace("-", " ")}
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingTask(task);
                              setIsModalOpen(true);
                            }}
                            aria-label={`Edit task ${task.title}`}
                            className="p-2 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-full transition-colors"
                          >
                            <Edit2 size={15} />
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(task)}
                            aria-label={`Delete task ${task.title}`}
                            className="p-2 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded-full transition-colors"
                          >
                            <Trash2 size={15} />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          </div>
        )}

        <AddTaskModal
          open={isModalOpen}
          onClose={() => {
            setIsModalOpen(false);
            setEditingTask(null);
          }}
          onTaskAdded={fetchDashboardData}
          editingTask={editingTask}
        />

        <ConfirmDialog
          open={Boolean(deleteTarget)}
          title="Delete Task"
          description={`Are you sure you want to delete "${deleteTarget?.title || ""}"? This cannot be undone.`}
          confirmLabel="Delete"
          loading={deleting}
          onConfirm={() => void handleConfirmDelete()}
          onCancel={() => setDeleteTarget(null)}
        />
      </main>
    </div>
  );
}
