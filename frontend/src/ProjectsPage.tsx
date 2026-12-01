import React, { useCallback, useEffect, useState } from "react";
import { Alert, Dialog, DialogContent, DialogTitle, IconButton } from "@mui/material";
import { Calendar, Edit2, Folder, FolderPlus, Trash2, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import Sidebar from "./Sidebar";
import { projectsApi } from "./api/services";
import ConfirmDialog from "./components/ConfirmDialog";
import PageHeader from "./components/PageHeader";
import { useToast } from "./context/ToastContext";
import { Project } from "./types";
import { formatDisplayDate } from "./utils/date";
import { extractErrorMessage } from "./utils/errors";

export default function ProjectsPage() {
  const navigate = useNavigate();
  const { showSuccess, showError } = useToast();

  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<Project | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState("planning");
  const [priority, setPriority] = useState("medium");
  const [dueDate, setDueDate] = useState("");
  const [tagsInput, setTagsInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null);
  const [deleting, setDeleting] = useState(false);

  const fetchProjects = useCallback(async () => {
    try {
      const list = await projectsApi.list();
      setProjects(list);
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to load projects."));
    } finally {
      setLoading(false);
    }
  }, [showError]);

  useEffect(() => {
    void fetchProjects();
  }, [fetchProjects]);

  const openCreateModal = () => {
    setEditingProject(null);
    setName("");
    setDescription("");
    setStatus("planning");
    setPriority("medium");
    setDueDate("");
    setTagsInput("");
    setFormError(null);
    setModalOpen(true);
  };

  const openEditModal = (e: React.MouseEvent, project: Project) => {
    e.stopPropagation();
    setEditingProject(project);
    setName(project.name || "");
    setDescription(project.description || "");
    setStatus(project.status || "planning");
    setPriority(project.priority || "medium");
    setDueDate(project.due_date || "");
    setTagsInput((project.tags || []).join(", "));
    setFormError(null);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setFormError("Project name is required.");
      return;
    }
    setSaving(true);
    setFormError(null);

    const parsedTags = tagsInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    const payload = {
      name: name.trim(),
      description: description.trim(),
      status,
      priority,
      due_date: dueDate || null,
      tags: parsedTags,
    };

    try {
      if (editingProject) {
        await projectsApi.update(editingProject.id, payload);
        showSuccess("Project updated.");
      } else {
        await projectsApi.create(payload);
        showSuccess("Project created.");
      }
      setModalOpen(false);
      await fetchProjects();
    } catch (err) {
      setFormError(extractErrorMessage(err, "Failed to save project."));
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await projectsApi.remove(deleteTarget.id);
      setProjects((prev) => prev.filter((p) => p.id !== deleteTarget.id));
      showSuccess("Project deleted.");
      setDeleteTarget(null);
    } catch (err) {
      showError(extractErrorMessage(err, "Failed to delete project."));
    } finally {
      setDeleting(false);
    }
  };

  const filteredProjects = projects.filter((p) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      p.name.toLowerCase().includes(q) ||
      (p.description || "").toLowerCase().includes(q) ||
      (p.tags || []).some((tag) => tag.toLowerCase().includes(q))
    );
  });

  const statusStyles: Record<string, string> = {
    planning: "bg-gray-100 text-gray-700",
    "in-progress": "bg-indigo-50 text-indigo-700",
    completed: "bg-emerald-50 text-emerald-700",
    "on-hold": "bg-amber-50 text-amber-700",
  };

  return (
    <div className="flex h-screen bg-gray-50 overflow-hidden relative">
      <Sidebar />

      <main className="flex-1 flex flex-col p-4 sm:p-6 lg:p-8 overflow-y-auto">
        <PageHeader
          title="Projects"
          subtitle="Organize initiatives, milestones, and deliverables"
          searchValue={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Search projects..."
          rightSlot={
            <button
              type="button"
              onClick={openCreateModal}
              className="flex items-center gap-2 px-4 py-2.5 bg-indigo-600 text-white rounded-xl text-sm font-bold hover:bg-indigo-700 transition-colors shadow-sm"
            >
              <FolderPlus size={18} aria-hidden="true" />
              New Project
            </button>
          }
        />

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-indigo-600 font-bold">
            Loading projects...
          </div>
        ) : filteredProjects.length === 0 ? (
          <div className="bg-white rounded-3xl p-12 text-center border border-gray-100 shadow-xs">
            <Folder size={44} className="mx-auto text-indigo-200 mb-3" aria-hidden="true" />
            <h2 className="text-lg font-bold text-gray-900">No projects found</h2>
            <p className="text-sm text-gray-500 mt-1 mb-5">
              {searchQuery
                ? "Try clearing your search filter."
                : "Create your first project to organize tasks and milestones."}
            </p>
            {!searchQuery && (
              <button
                type="button"
                onClick={openCreateModal}
                className="px-5 py-2.5 bg-indigo-600 text-white rounded-xl text-sm font-bold hover:bg-indigo-700"
              >
                Create Project
              </button>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
            {filteredProjects.map((project) => (
              <article
                key={project.id}
                onClick={() => navigate(`/projects/${project.id}`)}
                className="bg-white rounded-3xl p-6 border border-gray-100 shadow-xs hover:shadow-md hover:border-indigo-200 transition-all cursor-pointer flex flex-col justify-between group"
              >
                <div>
                  <div className="flex items-start justify-between gap-2 mb-3">
                    <span
                      className={`text-xs font-extrabold uppercase tracking-wider px-2.5 py-1 rounded-lg ${
                        statusStyles[project.status] || statusStyles.planning
                      }`}
                    >
                      {project.status.replace("-", " ")}
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={(e) => openEditModal(e, project)}
                        aria-label={`Edit project ${project.name}`}
                        className="p-1.5 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-lg transition-colors"
                      >
                        <Edit2 size={15} />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setDeleteTarget(project);
                        }}
                        aria-label={`Delete project ${project.name}`}
                        className="p-1.5 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                      >
                        <Trash2 size={15} />
                      </button>
                    </div>
                  </div>

                  <h2 className="text-lg font-bold text-gray-900 mb-2 group-hover:text-indigo-700 transition-colors">
                    {project.name}
                  </h2>
                  <p className="text-sm text-gray-500 line-clamp-2 mb-4">
                    {project.description || "No description provided."}
                  </p>
                </div>

                <div className="pt-4 border-t border-gray-100 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    {(project.tags || []).slice(0, 3).map((tag) => (
                      <span
                        key={tag}
                        className="text-[11px] font-bold bg-gray-100 text-gray-600 px-2 py-0.5 rounded"
                      >
                        #{tag}
                      </span>
                    ))}
                  </div>
                  {project.due_date && (
                    <span className="flex items-center gap-1 text-xs font-bold text-gray-500">
                      <Calendar size={12} aria-hidden="true" />
                      {formatDisplayDate(project.due_date)}
                    </span>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </main>

      <Dialog
        open={modalOpen}
        onClose={saving ? undefined : () => setModalOpen(false)}
        maxWidth="sm"
        fullWidth
        aria-labelledby="project-modal-title"
        PaperProps={{ sx: { borderRadius: "24px", p: 1 } }}
      >
        <DialogTitle
          id="project-modal-title"
          sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontWeight: 800 }}
        >
          <span>{editingProject ? "Edit Project" : "Create New Project"}</span>
          <IconButton
            onClick={() => setModalOpen(false)}
            disabled={saving}
            aria-label="Close project dialog"
            size="small"
          >
            <X size={20} />
          </IconButton>
        </DialogTitle>
        <DialogContent>
          {formError && (
            <Alert severity="error" onClose={() => setFormError(null)} sx={{ mb: 2, borderRadius: "12px" }}>
              {formError}
            </Alert>
          )}
          <form onSubmit={handleSave} className="flex flex-col gap-4 mt-1">
            <div>
              <label htmlFor="proj-name-input" className="block text-sm font-bold text-gray-700 mb-1">
                Project Name *
              </label>
              <input
                id="proj-name-input"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            <div>
              <label htmlFor="proj-desc-input" className="block text-sm font-bold text-gray-700 mb-1">
                Description
              </label>
              <textarea
                id="proj-desc-input"
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="proj-status-select" className="block text-sm font-bold text-gray-700 mb-1">
                  Status
                </label>
                <select
                  id="proj-status-select"
                  value={status}
                  onChange={(e) => setStatus(e.target.value)}
                  className="w-full px-3 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-indigo-500"
                >
                  <option value="planning">Planning</option>
                  <option value="in-progress">In Progress</option>
                  <option value="completed">Completed</option>
                  <option value="on-hold">On Hold</option>
                </select>
              </div>
              <div>
                <label htmlFor="proj-priority-select" className="block text-sm font-bold text-gray-700 mb-1">
                  Priority
                </label>
                <select
                  id="proj-priority-select"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value)}
                  className="w-full px-3 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-indigo-500"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="proj-due-input" className="block text-sm font-bold text-gray-700 mb-1">
                  Due Date
                </label>
                <input
                  id="proj-due-input"
                  type="date"
                  value={dueDate}
                  onChange={(e) => setDueDate(e.target.value)}
                  className="w-full px-3 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
              <div>
                <label htmlFor="proj-tags-input" className="block text-sm font-bold text-gray-700 mb-1">
                  Tags (comma-separated)
                </label>
                <input
                  id="proj-tags-input"
                  type="text"
                  value={tagsInput}
                  onChange={(e) => setTagsInput(e.target.value)}
                  placeholder="web, q4, design"
                  className="w-full px-3 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm font-medium focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
            </div>

            <div className="flex justify-end gap-3 pt-3 border-t border-gray-100">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                disabled={saving}
                className="px-4 py-2 rounded-xl text-sm font-bold text-gray-600 hover:bg-gray-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-5 py-2 rounded-xl text-sm font-bold bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {saving ? "Saving..." : editingProject ? "Save Project" : "Create Project"}
              </button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete Project"
        description={`Deleting "${deleteTarget?.name || ""}" will permanently remove this project and all of its tasks, milestones, and activity history.`}
        confirmLabel="Delete Project"
        loading={deleting}
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
