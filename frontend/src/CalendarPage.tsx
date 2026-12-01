import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, Calendar as CalendarIcon, ChevronLeft, ChevronRight, LayoutGrid } from "lucide-react";
import { Calendar, dateFnsLocalizer, View } from "react-big-calendar";
import format from "date-fns/format";
import getDay from "date-fns/getDay";
import enUS from "date-fns/locale/en-US";
import parse from "date-fns/parse";
import startOfWeek from "date-fns/startOfWeek";
import "react-big-calendar/lib/css/react-big-calendar.css";
import { useNavigate } from "react-router-dom";
import AddTaskModal from "./AddTaskModal";
import KanbanBoard from "./KanbanBoard";
import Sidebar from "./Sidebar";
import { projectsApi, tasksApi } from "./api/services";
import PageHeader from "./components/PageHeader";
import { useToast } from "./context/ToastContext";
import { Project, Task } from "./types";
import { parseLocalDateOnly } from "./utils/date";
import { extractErrorMessage } from "./utils/errors";

const locales = {
  "en-US": enUS,
};

const localizer = dateFnsLocalizer({
  format,
  parse,
  startOfWeek,
  getDay,
  locales,
});

interface CustomEvent {
  title: string;
  start: Date;
  end: Date;
  allDay?: boolean;
  resource: Task;
}

const CustomToolbar = (toolbar: {
  onNavigate: (action: "PREV" | "NEXT" | "TODAY") => void;
  onView: (view: View) => void;
  label: string;
  view: View;
}) => {
  return (
    <div className="flex flex-wrap justify-between items-center gap-3 mb-6 bg-white p-4 rounded-2xl shadow-xs border border-gray-100">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => toolbar.onNavigate("TODAY")}
          className="px-4 py-2 bg-indigo-50 text-indigo-700 rounded-lg text-sm font-bold hover:bg-indigo-100 transition-colors"
        >
          Today
        </button>
        <div className="flex items-center gap-1 bg-gray-50 p-1 rounded-xl border border-gray-100">
          <button
            type="button"
            onClick={() => toolbar.onNavigate("PREV")}
            aria-label="Previous period"
            className="p-1.5 text-gray-600 hover:bg-white hover:shadow-xs rounded-lg transition-all"
          >
            <ChevronLeft size={18} />
          </button>
          <button
            type="button"
            onClick={() => toolbar.onNavigate("NEXT")}
            aria-label="Next period"
            className="p-1.5 text-gray-600 hover:bg-white hover:shadow-xs rounded-lg transition-all"
          >
            <ChevronRight size={18} />
          </button>
        </div>
      </div>

      <span className="text-lg font-bold text-gray-900 tracking-tight">{toolbar.label}</span>

      <div className="flex items-center bg-gray-50 p-1 rounded-xl border border-gray-100">
        {(["month", "week", "day"] as View[]).map((view) => (
          <button
            key={view}
            type="button"
            onClick={() => toolbar.onView(view)}
            className={`px-4 py-1.5 rounded-lg text-sm font-bold capitalize transition-all ${
              toolbar.view === view
                ? "bg-white shadow-xs text-indigo-600"
                : "text-gray-600 hover:text-gray-800 hover:bg-gray-100/50"
            }`}
          >
            {view}
          </button>
        ))}
      </div>
    </div>
  );
};

export default function CalendarPage() {
  const navigate = useNavigate();
  const { showError } = useToast();

  const [tasks, setTasks] = useState<Task[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [viewMode, setViewMode] = useState<"kanban" | "calendar">("kanban");
  const [selectedFilter, setSelectedFilter] = useState("all");
  const [calendarView, setCalendarView] = useState<View>("month");
  const [calendarDate, setCalendarDate] = useState(new Date());
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<Task | null>(null);

  const fetchTasksAndProjects = useCallback(async () => {
    try {
      const [taskList, projectList] = await Promise.all([tasksApi.list(), projectsApi.list()]);
      setTasks(taskList);
      setProjects(projectList);
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to load board data."));
    }
  }, [showError]);

  useEffect(() => {
    void fetchTasksAndProjects();
  }, [fetchTasksAndProjects]);

  const filteredTasks = useMemo(
    () =>
      tasks.filter((t) => {
        if (selectedFilter === "all") return true;
        if (selectedFilter === "independent") return !t.project_id;
        return t.project_id === selectedFilter;
      }),
    [tasks, selectedFilter]
  );

  const calendarEvents: CustomEvent[] = useMemo(
    () =>
      filteredTasks
        .map((task): CustomEvent | null => {
          const localDate = parseLocalDateOnly(task.due_date);
          if (!localDate) return null;
          return {
            title: task.title,
            start: localDate,
            end: localDate,
            allDay: true,
            resource: task,
          };
        })
        .filter((ev): ev is CustomEvent => ev !== null),
    [filteredTasks]
  );

  const eventStyleGetter = (event: CustomEvent) => {
    const priority = event.resource?.priority;
    let backgroundColor = "#4f46e5";
    if (priority === "high") backgroundColor = "#dc2626";
    else if (priority === "medium") backgroundColor = "#d97706";
    else if (priority === "low") backgroundColor = "#059669";

    return {
      style: {
        backgroundColor,
        borderRadius: "8px",
        border: "none",
        color: "white",
        fontSize: "12px",
        fontWeight: 600,
        padding: "2px 6px",
      },
    };
  };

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
          title="Project Board"
          leftSlot={
            <button
              type="button"
              onClick={() => navigate("/dashboard")}
              aria-label="Back to Dashboard"
              className="p-2 bg-white rounded-full shadow-xs text-indigo-600 hover:bg-gray-50 border border-gray-100"
            >
              <ArrowLeft size={20} />
            </button>
          }
          rightSlot={
            <div className="flex flex-wrap items-center gap-3">
              <select
                aria-label="Filter tasks by project"
                value={selectedFilter}
                onChange={(e) => setSelectedFilter(e.target.value)}
                className="bg-white px-4 py-2 rounded-xl shadow-xs border border-gray-200 text-sm font-bold text-gray-700 outline-none focus:ring-2 focus:ring-indigo-500"
              >
                <option value="all">All Tasks</option>
                <option value="independent">Independent Tasks</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>

              <div className="bg-white p-1 rounded-xl shadow-xs border border-gray-200 flex items-center">
                <button
                  type="button"
                  onClick={() => setViewMode("kanban")}
                  aria-pressed={viewMode === "kanban"}
                  className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-sm font-bold transition-all ${
                    viewMode === "kanban"
                      ? "bg-indigo-50 text-indigo-700"
                      : "text-gray-600 hover:text-gray-800"
                  }`}
                >
                  <LayoutGrid size={16} aria-hidden="true" />
                  Kanban
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("calendar")}
                  aria-pressed={viewMode === "calendar"}
                  className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-sm font-bold transition-all ${
                    viewMode === "calendar"
                      ? "bg-indigo-50 text-indigo-700"
                      : "text-gray-600 hover:text-gray-800"
                  }`}
                >
                  <CalendarIcon size={16} aria-hidden="true" />
                  Calendar
                </button>
              </div>
            </div>
          }
        />

        {viewMode === "kanban" ? (
          <div className="flex-1 overflow-y-auto">
            <KanbanBoard
              tasks={filteredTasks}
              projects={projects}
              setTasks={setTasks}
              fetchTasks={fetchTasksAndProjects}
              onEditTask={(t) => {
                setEditingTask(t);
                setIsModalOpen(true);
              }}
            />
          </div>
        ) : (
          <div className="flex-1 bg-white rounded-3xl p-4 sm:p-6 shadow-xs border border-gray-100 min-h-[560px]">
            <Calendar
              localizer={localizer}
              events={calendarEvents}
              startAccessor="start"
              endAccessor="end"
              style={{ height: "100%", minHeight: "500px", fontFamily: '"Inter", sans-serif' }}
              eventPropGetter={eventStyleGetter}
              views={["month", "week", "day"]}
              view={calendarView}
              date={calendarDate}
              onView={(view) => setCalendarView(view)}
              onNavigate={(date) => setCalendarDate(date)}
              onSelectEvent={(event) => {
                setEditingTask(event.resource);
                setIsModalOpen(true);
              }}
              components={{
                toolbar: CustomToolbar as React.ComponentType<any>,
              }}
            />
          </div>
        )}

        <AddTaskModal
          open={isModalOpen}
          onClose={() => {
            setIsModalOpen(false);
            setEditingTask(null);
          }}
          onTaskAdded={fetchTasksAndProjects}
          editingTask={editingTask}
        />
      </main>
    </div>
  );
}
