import React, { useEffect, useRef, useState } from "react";
import { Alert, Dialog, DialogContent, DialogTitle, IconButton } from "@mui/material";
import { Calendar, Flag, Folder, Milestone as MilestoneIcon, Tag, X } from "lucide-react";
import { milestonesApi, projectsApi, tasksApi } from "./api/services";
import { useToast } from "./context/ToastContext";
import { Milestone, Project, Task, TaskPayload, TaskPriority, TaskStatus } from "./types";
import { extractErrorMessage } from "./utils/errors";

interface AddTaskModalProps {
  open: boolean;
  onClose: () => void;
  onTaskAdded: () => void | Promise<void>;
  editingTask?: Task | null;
  defaultProjectId?: string;
}

export default function AddTaskModal({
  open,
  onClose,
  onTaskAdded,
  editingTask,
  defaultProjectId,
}: AddTaskModalProps) {
  const { showSuccess } = useToast();

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState<TaskStatus>("todo");
  const [priority, setPriority] = useState<TaskPriority>("medium");
  const [category, setCategory] = useState("Uncategorized");
  const [dueDate, setDueDate] = useState("");
  const [projectId, setProjectId] = useState("");
  const [milestoneId, setMilestoneId] = useState("");

  const [projects, setProjects] = useState<Project[]>([]);
  const [milestones, setMilestones] = useState<Milestone[]>([]);
  const [loadingMilestones, setLoadingMilestones] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const milestoneReqSeq = useRef(0);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    let active = true;

    projectsApi
      .list()
      .then((list) => {
        if (active) setProjects(list);
      })
      .catch(() => {
        if (active) setProjects([]);
      });

    if (editingTask) {
      setTitle(editingTask.title || "");
      setDescription(editingTask.description || "");
      setStatus((editingTask.status as TaskStatus) || "todo");
      setPriority((editingTask.priority as TaskPriority) || "medium");
      setCategory(editingTask.category || "Uncategorized");
      setDueDate(editingTask.due_date || "");
      setProjectId(editingTask.project_id || "");
      setMilestoneId(editingTask.milestone_id || "");
    } else {
      setTitle("");
      setDescription("");
      setStatus("todo");
      setPriority("medium");
      setCategory("Uncategorized");
      setDueDate("");
      setProjectId(defaultProjectId || "");
      setMilestoneId("");
    }

    return () => {
      active = false;
    };
  }, [open, editingTask, defaultProjectId]);

  useEffect(() => {
    if (!open) return;
    const reqId = ++milestoneReqSeq.current;

    if (!projectId) {
      setMilestones([]);
      setMilestoneId("");
      setLoadingMilestones(false);
      return;
    }

    setLoadingMilestones(true);
    milestonesApi
      .list(projectId)
      .then((list) => {
        if (reqId !== milestoneReqSeq.current) return;
        setMilestones(list);
        setMilestoneId((prev) => (prev && list.some((m) => m.id === prev) ? prev : ""));
      })
      .catch(() => {
        if (reqId !== milestoneReqSeq.current) return;
        setMilestones([]);
        setMilestoneId("");
      })
      .finally(() => {
        if (reqId === milestoneReqSeq.current) {
          setLoadingMilestones(false);
        }
      });
  }, [projectId, open]);

  const handleProjectChange = (nextProjectId: string) => {
    setProjectId(nextProjectId);
    setMilestoneId("");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setErrorMsg("Task title is required.");
      return;
    }
    setSaving(true);
    setErrorMsg(null);

    const payload: TaskPayload = {
      title: title.trim(),
      description: description.trim() || null,
      status,
      priority,
      category: category || "Uncategorized",
      due_date: dueDate || null,
      project_id: projectId || null,
      milestone_id: projectId && milestoneId ? milestoneId : null,
    };

    try {
      if (editingTask) {
        await tasksApi.update(editingTask.id, payload);
        showSuccess("Task updated.");
      } else {
        await tasksApi.create({ ...payload, id: Date.now() });
        showSuccess("Task created.");
      }
      await onTaskAdded();
      onClose();
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, "Failed to save task."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={saving ? undefined : onClose}
      maxWidth="sm"
      fullWidth
      aria-labelledby="task-modal-title"
      PaperProps={{
        sx: {
          borderRadius: "24px",
          padding: "8px",
          boxShadow: "0 25px 50px -12px rgba(0, 0, 0, 0.25)",
        },
      }}
    >
      <DialogTitle
        id="task-modal-title"
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          fontWeight: 800,
          fontSize: "1.25rem",
          color: "#111827",
          pb: 1,
        }}
      >
        <span>{editingTask ? "Edit Task" : "Create New Task"}</span>
        <IconButton
          onClick={onClose}
          disabled={saving}
          aria-label="Close task dialog"
          size="small"
          sx={{ color: "#6B7280", "&:hover": { bgcolor: "#F3F4F6", color: "#111827" } }}
        >
          <X size={20} />
        </IconButton>
      </DialogTitle>

      <DialogContent sx={{ pt: 2 }}>
        {errorMsg && (
          <Alert severity="error" onClose={() => setErrorMsg(null)} sx={{ mb: 2.5, borderRadius: "12px" }}>
            {errorMsg}
          </Alert>
        )}

        <form onSubmit={handleSubmit} className="flex flex-col gap-5 mt-1">
          <div>
            <label htmlFor="task-title-input" className="block text-sm font-bold text-gray-700 mb-1.5">
              Task Title *
            </label>
            <input
              id="task-title-input"
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Implement OAuth integration"
              className="w-full px-4 py-3 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium text-gray-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 transition-all"
            />
          </div>

          <div>
            <label htmlFor="task-desc-input" className="block text-sm font-bold text-gray-700 mb-1.5">
              Description
            </label>
            <textarea
              id="task-desc-input"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Add any extra details or notes..."
              className="w-full px-4 py-3 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium text-gray-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 transition-all resize-none"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="task-project-select"
                className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
              >
                <Folder size={14} className="text-indigo-500" aria-hidden="true" /> Project (Optional)
              </label>
              <select
                id="task-project-select"
                value={projectId}
                onChange={(e) => handleProjectChange(e.target.value)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold text-gray-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer"
              >
                <option value="">Independent Task</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="task-milestone-select"
                className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
              >
                <MilestoneIcon size={14} className="text-purple-500" aria-hidden="true" /> Milestone
              </label>
              <select
                id="task-milestone-select"
                value={milestoneId}
                onChange={(e) => setMilestoneId(e.target.value)}
                disabled={!projectId || loadingMilestones}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold text-gray-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer disabled:opacity-50"
              >
                <option value="">
                  {loadingMilestones ? "Loading milestones..." : "None / General"}
                </option>
                {milestones.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="task-category-select"
                className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
              >
                <Tag size={14} className="text-emerald-500" aria-hidden="true" /> Category
              </label>
              <select
                id="task-category-select"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold text-gray-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer"
              >
                <option value="Uncategorized">Uncategorized</option>
                <option value="Frontend">Frontend</option>
                <option value="Backend">Backend</option>
                <option value="Design">Design</option>
                <option value="DevOps">DevOps</option>
                <option value="Marketing">Marketing</option>
                <option value="Research">Research</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="task-priority-select"
                className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
              >
                <Flag size={14} className="text-amber-500" aria-hidden="true" /> Priority
              </label>
              <select
                id="task-priority-select"
                value={priority}
                onChange={(e) => setPriority(e.target.value as TaskPriority)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold text-gray-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer"
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="task-status-select"
                className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
              >
                Status
              </label>
              <select
                id="task-status-select"
                value={status}
                onChange={(e) => setStatus(e.target.value as TaskStatus)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold text-gray-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer"
              >
                <option value="todo">To Do</option>
                <option value="in-progress">In Progress</option>
                <option value="done">Done</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="task-due-input"
                className="flex items-center gap-1.5 text-sm font-bold text-gray-700 mb-1.5"
              >
                <Calendar size={14} className="text-gray-500" aria-hidden="true" /> Due Date
              </label>
              <input
                id="task-due-input"
                type="date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold text-gray-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer"
              />
            </div>
          </div>

          <div className="flex justify-end gap-3 mt-2 pt-4 border-t border-gray-100">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="px-5 py-2.5 rounded-xl font-bold text-sm text-gray-600 hover:bg-gray-100 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-6 py-2.5 rounded-xl font-bold text-sm text-white bg-indigo-600 hover:bg-indigo-700 shadow-md shadow-indigo-600/20 transition-all disabled:opacity-50"
            >
              {saving ? "Saving..." : editingTask ? "Save Changes" : "Create Task"}
            </button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
