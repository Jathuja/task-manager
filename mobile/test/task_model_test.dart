import 'package:flutter_test/flutter_test.dart';
import 'package:task_manager_mobile/models/task.dart';

void main() {
  test(
      'task round-trip preserves description and milestone with canonical status',
      () {
    final task = TaskModel.fromJson({
      'id': 'task-1',
      'title': 'Prepare release',
      'description': 'Check the mobile release notes',
      'status': 'inprogress',
      'priority': 'high',
      'project_id': 'project-1',
      'milestone_id': 'milestone-1',
    });

    expect(task.status, 'in-progress');
    expect(task.isInProgress, isTrue);
    expect(task.toJson()['description'], 'Check the mobile release notes');
    expect(task.toJson()['milestone_id'], 'milestone-1');
    expect(task.toJson()['id'], 'task-1');
  });
}
