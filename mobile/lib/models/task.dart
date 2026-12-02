const Object _unset = Object();

class TaskModel {
  final dynamic id; // int or String as returned by backend
  final String title;
  final String? description;
  final String status; // todo | in-progress | done
  final String priority; // high | medium | low
  final String? dueDate; // YYYY-MM-DD
  final String? projectId;
  final String? milestoneId;
  final String? category;
  final int order;
  final String? assigneeId;
  final String? createdAt;

  const TaskModel({
    required this.id,
    required this.title,
    required this.status,
    required this.priority,
    this.description,
    this.dueDate,
    this.projectId,
    this.milestoneId,
    this.category,
    this.order = 0,
    this.assigneeId,
    this.createdAt,
  });

  factory TaskModel.fromJson(Map<String, dynamic> json) => TaskModel(
        id: json['id'],
        title: json['title'] as String,
        status: _normalizeStatus(json['status'] as String? ?? 'todo'),
        priority: (json['priority'] as String? ?? 'medium').toLowerCase(),
        description: json['description'] as String?,
        dueDate: json['due_date'] as String?,
        projectId: json['project_id'] as String?,
        milestoneId: json['milestone_id'] as String?,
        category: json['category'] as String?,
        order: (json['order'] as int?) ?? 0,
        assigneeId: json['assignee_id'] as String?,
        createdAt: json['created_at'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'title': title,
        'description': description,
        'status': status,
        'priority': priority,
        'due_date': dueDate,
        'project_id': projectId,
        'milestone_id': milestoneId,
        'category': category,
        'order': order,
        'assignee_id': assigneeId,
      };

  TaskModel copyWith({
    dynamic id,
    String? title,
    Object? description = _unset,
    String? status,
    String? priority,
    Object? dueDate = _unset,
    Object? projectId = _unset,
    Object? milestoneId = _unset,
    Object? category = _unset,
    int? order,
    Object? assigneeId = _unset,
    Object? createdAt = _unset,
  }) =>
      TaskModel(
        id: id ?? this.id,
        title: title ?? this.title,
        description: identical(description, _unset)
            ? this.description
            : description as String?,
        status: status ?? this.status,
        priority: priority ?? this.priority,
        dueDate: identical(dueDate, _unset) ? this.dueDate : dueDate as String?,
        projectId: identical(projectId, _unset)
            ? this.projectId
            : projectId as String?,
        milestoneId: identical(milestoneId, _unset)
            ? this.milestoneId
            : milestoneId as String?,
        category:
            identical(category, _unset) ? this.category : category as String?,
        order: order ?? this.order,
        assigneeId: identical(assigneeId, _unset)
            ? this.assigneeId
            : assigneeId as String?,
        createdAt: identical(createdAt, _unset)
            ? this.createdAt
            : createdAt as String?,
      );

  bool get isDone => status == 'done';
  bool get isInProgress => status == 'in-progress';
  bool get isTodo => status == 'todo';

  bool get isOverdue {
    if (dueDate == null || isDone) return false;
    try {
      final due = DateTime.parse(dueDate!);
      final today = DateTime.now();
      return DateTime(due.year, due.month, due.day)
          .isBefore(DateTime(today.year, today.month, today.day));
    } catch (_) {
      return false;
    }
  }

  static String _normalizeStatus(String value) {
    final normalized = value.toLowerCase();
    return normalized == 'inprogress' || normalized == 'in_progress'
        ? 'in-progress'
        : normalized;
  }
}
