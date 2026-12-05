
export type DagStatus =
  | "Success"
  | "Failed"
  | "In Progress"
  | "Paused"
  | "Inactive"
  | "Unknown"
  | "";

export interface Dag {
  id: number;
  source: string;
  status: DagStatus;
  name: string;
  criticality: string;
  dagTaskName:string;
  dagTaskStatus:string;
  businessUnit: string;
  date: string;
  duration: string;
  owner: string;
  startedBy: string;
  runId: string;
  applicationId:string;
  endTime: string;
  task?: Task;
  dagStartTime?: string;
  dagDuration?: string;
}

export interface Task {
  id: number;
  mapIndex?: number;
  name: string;
  hierarchyLevel:String
  status: string;
  owner: string;
  startTime: string;
  endTime: string;
  duration: string;
  dagTaskStatus: string;
}

// Historical execution of a DAG
export interface DagRun {
  id: number;
  dagId: number;
  source?: string;
  runId: string;
  status: DagStatus;
  name: string;
  class: string;
  date: string;
  duration: string;
  owner: string;
  startedBy: string;
  endTime: string;
}

// Historical execution of a DAG
export interface TaskRunHistory {
  id: number;
  dagId: number;
  runId: string;
  status: DagStatus;
  name: string;
  class: string;
  date: string;
  duration: string;
  owner: string;
  startedBy: string;
  endTime: string;
  taskId:string;
}

export interface TaskDetails {
  task_id: string;
  command: string;
  profile: string;
  hostname: string;
  task_type: string;
  owner:string;
  description:string;
  category:string;
  runTime:string;
  citicalPath:string;
  slo:string;
  severity:string;
  supportGroup:string;
}

// Tasks belonging to an individual DAG run
export interface RunTask extends Task {
  runId: string;
}

export interface SearchFilters {
  dagName: string;
  unitName: string;
  taskName: string;
  applicationId:string;
  status: string;
  startDate: string;
  endDate: string;
}

export interface DagDependency {
    source: string;
    dag_id: string | null;
    task_ids: string[];
}

export interface DagDependencies {
    upstream: DagDependency[];
    downstream: DagDependency[];
}


