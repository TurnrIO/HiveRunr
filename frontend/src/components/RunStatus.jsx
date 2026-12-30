/** Status of a run as a coloured label, with the number of retries. */
export function RunStatus({ run }) {
  const { status, retry_count: retries = 0 } = run;
  const title = status === "dead" ? "Failed after all retries"
    : retries > 0 ? `${retries} ${retries === 1 ? "retry" : "retries"}` : undefined;
  return (
    <span className={`badge badge-${status}`} title={title}>
      {status}{retries > 0 && status !== "dead" ? ` · ${retries}↺` : ""}
    </span>
  );
}
