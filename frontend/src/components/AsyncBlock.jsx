/**
 * Renders the right thing for a useApi() result: a loading placeholder, an error with a retry
 * button, an empty-state message, or the content. Every panel uses this, so loading and failure
 * look and read the same everywhere.
 */
export function AsyncBlock({ result, label, isEmpty, empty, minHeight = 120, children }) {
  const { status, data, error, retry } = result;

  if (status === 'idle') return null;

  if (!data && status === 'loading') {
    return (
      <div className="skeleton" style={{ minHeight }} aria-busy="true">
        <span className="sr-only">Loading {label}</span>
      </div>
    );
  }

  if (!data && status === 'error') {
    return <ErrorNote error={error} onRetry={retry} label={label} minHeight={minHeight} />;
  }

  const refreshing = status === 'refreshing';
  return (
    <div className={refreshing ? 'async is-refreshing' : 'async'} aria-busy={refreshing}>
      {status === 'error' && <ErrorNote error={error} onRetry={retry} label={label} compact />}
      {isEmpty?.(data) ? <p className="empty-note">{empty}</p> : children(data)}
    </div>
  );
}

export function ErrorNote({ error, onRetry, label, compact = false, minHeight }) {
  const message = error?.userMessage ?? 'Something went wrong while loading this data.';
  return (
    <div className={compact ? 'error-note error-note--compact' : 'error-note'} role="alert" style={{ minHeight }}>
      <p>
        <strong>{compact ? `Couldn't refresh ${label}.` : `Couldn't load ${label}.`}</strong> {message}
      </p>
      {onRetry && (
        <button type="button" className="btn btn--quiet" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}
