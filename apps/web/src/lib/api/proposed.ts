/** Normalized record used by the metadata-backed Home dashboard. */
export type RunRecord = {
  /** Source identifies the Airflow environment. */
  source?: string | null;
  business_unit?: string | null;
  /** "DAG" or "Task". */
  type?: string | null;
  /** Airflow's names (see API-031), for example success, failed, running, up_for_retry. */
  state?: string | null;
  /** Mandatory. */
  dag_id?: string | null;
  /** The task name; null for a DAG run. */
  task_id?: string | null;
  /** ISO 8601 with a UTC offset, up to 6 fractional digits. */
  start_date?: string | null;
  end_date?: string | null;
  /** "HH:MM:SS.ffffff". */
  elapsed_time?: string | null;
  /** Business date; legacy feed values may require normalization. */
  business_date?: string | null;
};

/**
 * Calendar lifecycle status. The calendar service returns `status`.
 *
 *   POST /v1/calendars/{calendar_name}/activate    -> 200 Calendar
 *   POST /v1/calendars/{calendar_name}/deactivate  -> 200 Calendar
 *
 * Amendments to inactive calendars answer 409 CONFLICT. Upload behavior is unchanged.
 */
export type CalendarStatusFields = {
  active?: boolean;
  status?: "ACTIVE" | "INACTIVE";
};

export const isActive = (calendar: CalendarStatusFields): boolean =>
  calendar.status ? calendar.status === "ACTIVE" : calendar.active !== false;
