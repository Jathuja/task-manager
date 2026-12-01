import React from "react";
import { DragDropContext, Droppable, DropResult } from "@hello-pangea/dnd";
import { tasksApi } from "./api/services";
import { useToast } from "./context/ToastContext";
import TaskCard from "./TaskCard";
import { Project, Task, TaskReorderItem, TaskStatus } from "./types";
import { extractErrorMessage } from "./utils/errors";

interface KanbanBoardProps {
  tasks: Task[];
  projects: Project[];
  setTasks: React.Dispatch<React.SetStateAction<Task[]>>;
  fetchTasks: () => Promise<void> | void;
  onEditTask: (task: Task) => void;
}

const COLUMNS: Array<{ id: TaskStatus; title: string; headerBg: string; dotColor: string }> = [
  { id: "todo", title: "To Do", headerBg: "bg-gray-100", dotColor: "bg-gray-400" },
  { id: "in-progress", title: "In Progress", headerBg: "bg-indigo-50", dotColor: "bg-indigo-500" },
  { id: "done", title: "Done", headerBg: "bg-emerald-50", dotColor: "bg-emerald-500" },
];

export default function KanbanBoard({
  tasks,
  projects,
  setTasks,
  fetchTasks,
  onEditTask,
}: KanbanBoardProps) {
  const { showError } = useToast();

  const handleDragEnd = async (result: DropResult) => {
    const { destination, source, draggableId } = result;
    if (!destination) return;
    if (destination.droppableId === source.droppableId && destination.index === source.index) {
      return;
    }

    const sourceStatus = source.droppableId as TaskStatus;
    const destStatus = destination.droppableId as TaskStatus;

    const columnMap: Record<TaskStatus, Task[]> = {
      todo: tasks.filter((t) => t.status === "todo").sort((a, b) => (a.order ?? 0) - (b.order ?? 0)),
      "in-progress": tasks
        .filter((t) => t.status === "in-progress")
        .sort((a, b) => (a.order ?? 0) - (b.order ?? 0)),
      done: tasks.filter((t) => t.status === "done").sort((a, b) => (a.order ?? 0) - (b.order ?? 0)),
    };

    const sourceList = [...columnMap[sourceStatus]];
    const movedIdx = sourceList.findIndex((t) => String(t.id) === draggableId);
    if (movedIdx === -1) return;

    const [movedTask] = sourceList.splice(movedIdx, 1);
    const updatedMovedTask: Task = { ...movedTask, status: destStatus };

    const destList = sourceStatus === destStatus ? sourceList : [...columnMap[destStatus]];
    destList.splice(destination.index, 0, updatedMovedTask);

    const reorderItems: TaskReorderItem[] = [];
    if (sourceStatus === destStatus) {
      destList.forEach((item, idx) => {
        reorderItems.push({ id: item.id, order: idx, status: destStatus });
      });
    } else {
      sourceList.forEach((item, idx) => {
        reorderItems.push({ id: item.id, order: idx, status: sourceStatus });
      });
      destList.forEach((item, idx) => {
        reorderItems.push({ id: item.id, order: idx, status: destStatus });
      });
    }

    const orderLookup = new Map<string, TaskReorderItem>(
      reorderItems.map((it) => [String(it.id), it])
    );
    const previousTasks = tasks;
    const optimisticTasks = tasks.map((t) => {
      const update = orderLookup.get(String(t.id));
      if (!update) return t;
      return {
        ...t,
        order: update.order,
        status: (update.status || t.status) as TaskStatus,
      };
    });

    setTasks(optimisticTasks);

    try {
      await tasksApi.reorder(reorderItems);
      await fetchTasks();
    } catch (err) {
      setTasks(previousTasks);
      showError(extractErrorMessage(err, "Could not save task order."));
    }
  };

  return (
    <DragDropContext onDragEnd={handleDragEnd}>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 h-full min-h-[520px]">
        {COLUMNS.map((col) => {
          const colTasks = tasks
            .filter((t) => t.status === col.id)
            .sort((a, b) => (a.order ?? 0) - (b.order ?? 0));

          return (
            <section
              key={col.id}
              aria-label={`${col.title} column`}
              className="flex flex-col bg-gray-100/70 rounded-3xl p-4 border border-gray-200/70"
            >
              <div className="flex justify-between items-center mb-4 px-2 pt-1">
                <div className="flex items-center gap-2.5">
                  <div className={`w-2.5 h-2.5 rounded-full ${col.dotColor}`} aria-hidden="true" />
                  <h3 className="font-extrabold text-gray-800 text-sm uppercase tracking-wider">
                    {col.title}
                  </h3>
                </div>
                <span className="bg-white text-gray-700 text-xs font-extrabold px-2.5 py-1 rounded-full shadow-xs border border-gray-100">
                  {colTasks.length}
                </span>
              </div>

              <Droppable droppableId={col.id}>
                {(provided, snapshot) => (
                  <div
                    ref={provided.innerRef}
                    {...provided.droppableProps}
                    className={`flex-1 flex flex-col gap-3 rounded-2xl p-2 transition-colors min-h-[200px] ${
                      snapshot.isDraggingOver ? "bg-indigo-50/70 ring-2 ring-indigo-300" : ""
                    }`}
                  >
                    {colTasks.length === 0 && !snapshot.isDraggingOver && (
                      <div className="text-center py-8 text-xs font-semibold text-gray-400">
                        No tasks in {col.title}
                      </div>
                    )}
                    {colTasks.map((task, idx) => (
                      <TaskCard
                        key={String(task.id)}
                        task={task}
                        index={idx}
                        project={projects.find((p) => p.id === task.project_id)}
                        onEdit={onEditTask}
                      />
                    ))}
                    {provided.placeholder}
                  </div>
                )}
              </Droppable>
            </section>
          );
        })}
      </div>
    </DragDropContext>
  );
}
