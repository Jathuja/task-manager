import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, Clock, Edit2, Milestone as MilestoneIcon, ShieldAlert } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";
import AddTaskModal from "./AddTaskModal";
import Sidebar from "./Sidebar";
import { milestonesApi, projectsApi, tasksApi } from "./api/services";
import PageHeader from "./components/PageHeader";
import { useToast } from "./context/ToastContext";
import { Milestone, Project, Task, TaskProgressStat } from "./types";
import { formatDisplayDate, isDateOnlyOverdue } from "./utils/date";
import { extractErrorMessage } from "./utils/errors";

const CATEGORY_COLORS = ["#4f46e5", "#10b981", "#f59e0b", "#ec4899", "#8b5cf6", "#06b6d4"];

export default function TrackingPage() {
  const { showError } = useToast();

  const [tasks, setTasks] = useState<Task[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [milestones, setMilestones] = useState<Milestone[]>([]);
  const [projectProgress, setProjectProgress] = useState<TaskProgressStat[]>([]);
  const [selectedFilter, setSelectedFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(true);

  const [showTaskModal, setShowTaskModal] = useState(false);
  const [editingTask, setEditingTask] = useState<Task | null>(null);

  const fetchTrackingData = useCallback(async () => {
    setLoading(true);
    try {
      const [taskList, projectList, milestoneList] = await Promise.all([
        tasksApi.list(),
        projectsApi.list(),
        milestonesApi.list(),
      ]);
      setTasks(taskList);
      setProjects(projectList);
      setMilestones(milestoneList);
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to load tracking metrics."));
    } finally {
      setLoading(false);
    }
  }, [showError]);

  useEffect(() => {
    void fetchTrackingData();
  }, [fetchTrackingData]);

  useEffect(() => {
    if (selectedFilter === "all" || selectedFilter === "independent") {
      setProjectProgress([]);
      return;
    }
    let active = true;
    tasksApi
      .progress(selectedFilter)
      .then((stats) => {
        if (active) setProjectProgress(stats);
      })
      .catch(() => {
        if (active) setProjectProgress([]);
      });
    return () => {
      active = false;
    };
  }, [selectedFilter]);

  const filteredTasks = tasks.filter((t) => {
    if (selectedFilter === "independent" && t.project_id) return false;
    if (selectedFilter !== "all" && selectedFilter !== "independent" && t.project_id !== selectedFilter) {
      return false;
    }
    if (searchQuery.trim() && !t.title.toLowerCase().includes(searchQuery.toLowerCase())) {
      return false;
    }
    return true;
  });

  const totalTasks = filteredTasks.length;
  const completedTasks = filteredTasks.filter((t) => t.status === "done").length;
  const overallProgress = totalTasks > 0 ? Math.round((completedTasks / totalTasks) * 100) : 0;

  const overdueTasks = filteredTasks.filter((t) => isDateOnlyOverdue(t.due_date, t.status));
  const highPriorityOpenTasks = filteredTasks.filter(
    (t) => t.priority === "high" && t.status !== "done" && !isDateOnlyOverdue(t.due_date, t.status)
  );

  const categoryTotals: Record<string, { total: number; done: number }> = {};
  for (const t of filteredTasks) {
    const cat = t.category || "Uncategorized";
    if (!categoryTotals[cat]) categoryTotals[cat] = { total: 0, done: 0 };
    categoryTotals[cat].total += 1;
    if (t.status === "done") categoryTotals[cat].done += 1;
  }

  const chartData = Object.entries(categoryTotals).map(([name, counts], idx) => ({
    name,
    Completion: Math.round((counts.done / counts.total) * 100),
    fill: CATEGORY_COLORS[idx % CATEGORY_COLORS.length],
  }));

  const visibleMilestones = milestones.filter((m) => {
    if (selectedFilter === "independent") return false;
    if (selectedFilter !== "all" && m.project_id !== selectedFilter) return false;
    if (searchQuery.trim() && !m.name.toLowerCase().includes(searchQuery.toLowerCase())) return false;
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
          title="Tracking & Velocity"
          searchValue={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Filter tasks or milestones..."
          rightSlot={
            <select
              aria-label="Track scope"
              value={selectedFilter}
              onChange={(e) => setSelectedFilter(e.target.value)}
              className="bg-white px-4 py-2 rounded-xl shadow-xs border border-gray-200 text-sm font-bold text-indigo-700 outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="all">Track: All Tasks</option>
              <option value="independent">Track: Independent</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  Track: {p.name}
                </option>
              ))}
            </select>
          }
        />

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-indigo-600 font-bold">
            Loading metrics...
          </div>
        ) : (
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
            <div className="xl:col-span-2 flex flex-col gap-6">
              {/* Velocity Banner */}
              <div className="bg-indigo-600 p-6 sm:p-8 rounded-3xl text-white shadow-md flex flex-wrap justify-between items-center gap-4">
                <div>
                  <h2 className="text-2xl sm:text-3xl font-bold mb-2">Overall Velocity</h2>
                  <p className="text-indigo-100 font-medium max-w-md">
                    Completed {completedTasks} out of {totalTasks} tasks in this view.
                  </p>
                  {projectProgress.length > 0 && (
                    <div className="flex flex-wrap gap-3 mt-3 text-xs font-bold text-indigo-100">
                      {projectProgress.map((stat) => (
                        <span key={stat._id} className="bg-white/15 px-2.5 py-1 rounded-lg uppercase">
                          {stat._id}: {stat.total}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <div className="w-28 h-28 flex items-center justify-center rounded-full bg-indigo-500 border-4 border-indigo-400 shadow-inner">
                  <span className="text-3xl font-black">{overallProgress}%</span>
                </div>
              </div>

              {/* Module Completion Chart */}
              <div className="bg-white p-6 rounded-3xl shadow-xs border border-gray-100 h-96">
                <h3 className="text-lg font-bold text-gray-900 mb-6">Module Completion Status</h3>
                {chartData.length > 0 ? (
                  <ResponsiveContainer width="100%" height="85%">
                    <BarChart data={chartData} margin={{ top: 20, right: 20, left: 0, bottom: 5 }} barSize={36}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E5E7EB" />
                      <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: "#4B5563", fontSize: 12, fontWeight: 600 }} />
                      <YAxis axisLine={false} tickLine={false} domain={[0, 100]} tickFormatter={(val) => `${val}%`} />
                      <RechartsTooltip formatter={(value) => [`${value}%`, "Completion"]} />
                      <Bar dataKey="Completion" radius={[8, 8, 0, 0]}>
                        {chartData.map((entry) => (
                          <Cell key={entry.name} fill={entry.fill} />
                        ))}
                        <LabelList dataKey="Completion" position="top" formatter={(val: unknown) => `${val}%`} />
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-full flex items-center justify-center text-gray-500 font-medium">
                    No category data available.
                  </div>
                )}
              </div>
            </div>

            <div className="flex flex-col gap-6">
              {/* Overdue Tasks */}
              <div className="bg-white p-6 rounded-3xl shadow-xs border border-gray-100">
                <h3 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
                  <ShieldAlert size={20} className="text-red-600" aria-hidden="true" />
                  Overdue Tasks ({overdueTasks.length})
                </h3>
                {overdueTasks.length > 0 ? (
                  <div className="flex flex-col gap-2.5">
                    {overdueTasks.slice(0, 4).map((task) => (
                      <div
                        key={String(task.id)}
                        className="p-3 bg-red-50 rounded-xl border border-red-100 flex items-start justify-between gap-2"
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <AlertCircle className="text-red-600 shrink-0 mt-0.5" size={16} aria-hidden="true" />
                          <div className="min-w-0">
                            <p className="text-sm font-bold text-red-900 truncate">{task.title}</p>
                            <p className="text-xs font-semibold text-red-700 mt-0.5 flex items-center gap-1">
                              <Clock size={12} aria-hidden="true" />
                              Due {formatDisplayDate(task.due_date)}
                            </p>
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingTask(task);
                            setShowTaskModal(true);
                          }}
                          aria-label={`Edit overdue task ${task.title}`}
                          className="p-1.5 text-red-600 hover:bg-red-100 rounded-lg"
                        >
                          <Edit2 size={14} />
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm font-medium text-emerald-700 bg-emerald-50 p-3.5 rounded-xl border border-emerald-100">
                    No overdue tasks.
                  </p>
                )}
              </div>

              {/* High-Priority Open Tasks */}
              <div className="bg-white p-6 rounded-3xl shadow-xs border border-gray-100">
                <h3 className="text-lg font-bold text-gray-900 mb-3">
                  High-Priority Open ({highPriorityOpenTasks.length})
                </h3>
                {highPriorityOpenTasks.length > 0 ? (
                  <div className="flex flex-col gap-2">
                    {highPriorityOpenTasks.slice(0, 4).map((task) => (
                      <div
                        key={String(task.id)}
                        className="p-3 bg-amber-50 rounded-xl border border-amber-100 flex items-center justify-between gap-2"
                      >
                        <span className="text-sm font-bold text-amber-900 truncate">{task.title}</span>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingTask(task);
                            setShowTaskModal(true);
                          }}
                          aria-label={`Edit high priority task ${task.title}`}
                          className="p-1 text-amber-700 hover:bg-amber-100 rounded"
                        >
                          <Edit2 size={14} />
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-gray-500">No upcoming high-priority tasks.</p>
                )}
              </div>

              {/* Real Milestone Tracker */}
              <div className="bg-white p-6 rounded-3xl shadow-xs border border-gray-100 flex-1">
                <h3 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
                  <MilestoneIcon size={18} className="text-indigo-600" aria-hidden="true" />
                  Milestones
                </h3>
                {visibleMilestones.length > 0 ? (
                  <div className="relative border-l-2 border-indigo-100 ml-3 pl-5 flex flex-col gap-5 py-1">
                    {visibleMilestones.map((m) => {
                      const dotColor =
                        m.status === "Completed"
                          ? "bg-emerald-500"
                          : m.status === "In Progress"
                            ? "bg-indigo-600"
                            : "bg-gray-300";
                      return (
                        <div key={m.id} className="relative">
                          <div
                            className={`absolute -left-[27px] w-4 h-4 rounded-full border-4 border-white shadow-xs ${dotColor}`}
                          />
                          <p className="text-sm font-bold text-gray-900">{m.name}</p>
                          <p className="text-xs font-semibold text-gray-500 mt-0.5">
                            {m.status}
                            {m.due_date ? ` • ${formatDisplayDate(m.due_date)}` : ""}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <p className="text-sm text-gray-500">
                    No milestones found for this selection.
                  </p>
                )}
              </div>
            </div>
          </div>
        )}
      </main>

      <AddTaskModal
        open={showTaskModal}
        onClose={() => {
          setShowTaskModal(false);
          setEditingTask(null);
        }}
        onTaskAdded={fetchTrackingData}
        editingTask={editingTask}
      />
    </div>
  );
}
