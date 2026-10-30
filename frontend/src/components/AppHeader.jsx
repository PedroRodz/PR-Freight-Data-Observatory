import { useSyncExternalStore } from 'react';
import { refreshTracker } from '../lib/refreshTracker.js';

export function AppHeader({ meta, metaError }) {
  const last = useSyncExternalStore(refreshTracker.subscribe, refreshTracker.getSnapshot);

  return (
    <header className="app-header">
      <div className="app-header__title">
        <h1>Freight Data Observatory</h1>
        <p>Puerto Rico's trade with the world and the U.S. mainland, by sea and air</p>
      </div>
      <div className="app-header__status">
        {meta && (
          <span className="badge" title={`${meta.dataset.name}. Downloaded ${meta.dataset.accessed_on.join(' and ')}.`}>
            {meta.dataset.is_mock ? 'Sample data' : 'U.S. Census data'}
          </span>
        )}
        {last && (
          <span className={last.ms > 1000 ? 'timing timing--slow' : 'timing'} title="Time from your last filter change until the map, indicators and comparison finished updating. Target: under 1 second.">
            {last.failed ? 'Some views failed to update' : `Views updated in ${last.ms.toLocaleString('en-US')} ms`}
          </span>
        )}
      </div>
      {metaError && (
        <p className="app-header__alert" role="alert">
          {metaError.status === 0
            ? "Can't reach the observatory server. Start the backend, then reload this page."
            : `The observatory server is running but its data isn't available. ${metaError.userMessage}`}
        </p>
      )}
    </header>
  );
}
