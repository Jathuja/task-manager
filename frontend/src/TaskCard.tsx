import React from "react";
import { Draggable } from "@hello-pangea/dnd";
import { Calendar, Edit2 } from "lucide-react";
import { Project, Task } from "./types";
import { formatDisplayDate, isDateOnlyOverdue } from "./utils/date";

interface TaskCardProps {
  task: Task;
  index: number;
  project?: Project;
  onEdit: (task: Task) => void;
}

export default function TaskCard({ task, index, project, onEdit }: TaskCardProps) {
  const priorityColors: Record<string, string> = {
    high: "bg-red-50 text-red-700 border-red-200",
    medium: "bg-amber-50 text-amber-700 border-amber-200",
    low: "bg-emerald-50 text-emerald-700 border-emerald-200",
  };
  const overdue = isDateOnlyOverdue(task.due_date, task.status);

  return (
    <Draggable draggableId={String(task.id)} index={index}>
      {(provided, snapshot) => (
        <div
          ref={provided.innerRef}
          {...provided.draggableProps}
          {...provided.dragHandleProps}
          className={`bg-white p-4 rounded-2xl border transition-all duration-200 group ${
            snapshot.isDragging
              ? "shadow-xl border-indigo-400 scale-[1.02] rotate-1"
              : "border-gray-100 shadow-sm hover:shadow-md hover:border-indigo-200"
          }`}
        >
          <div className="flex justify-between items-start gap-2 mb-2.5">
            <div className="flex flex-wrap gap-1.5">
              {project ? (
                <span className="text-[11px] font-bold px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 border border-indigo-100 max-w-[140px] truncate">
                  {project.name}
                </span>
              ) : (
                <span className="text-[11px] font-bold px-2 py-0.5 rounded-md bg-gray-100 text-gray-600">
                  Independent
                </span>
              )}
              {task.category && task.category !== "Uncategorized" && (
                <span className="text-[11px] font-bold px-2 py-0.5 rounded-md bg-purple-50 text-purple-700 border border-purple-100">
                  {task.category}
                </span>
              )}
            </div>

            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onEdit(task);
              }}
              aria-label={`Edit task ${task.title}`}
              className="opacity-100 sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100 p-1 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-lg transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              title="Edit Task"
            >
              <Edit2 size={14} />
            </button>
          </div>

          <h4 className="font-bold text-gray-900 text-sm mb-1.5 leading-snug">{task.title}</h4>
          {task.description && (
            <p className="text-xs text-gray-500 line-clamp-2 mb-3 leading-relaxed">
              {task.description}
            </p>
          )}

          <div className="flex justify-between items-center pt-2.5 border-t border-gray-50 mt-2">
            <span
              className={`text-[11px] font-extrabold uppercase tracking-wider px-2 py-0.5 rounded-md border ${
                priorityColors[task.priority] || priorityColors.medium
              }`}
            >
              {task.priority}
            </span>

            {task.due_date && (
              <div
                className={`flex items-center gap-1 text-xs font-bold ${
                  overdue ? "text-red-600" : "text-gray-500"
                }`}
              >
                <Calendar size={12} aria-hidden="true" />
                <span>{formatDisplayDate(task.due_date)}</span>
              </div>
            )}
          </div>
        </div>
      )}
    </Draggable>
  );
}
