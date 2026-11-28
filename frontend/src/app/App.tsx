import { ErrorBoundary } from '@/ui/ErrorBoundary';

import { Crash } from './Crash';
import { Router } from './router';
import { NotFound, routes } from './routes';
import { SessionProvider } from './session';
import { ThemeProvider } from './theme';

export function App() {
  return (
    <ThemeProvider>
      <SessionProvider>
        {/* Inside the providers, so trying again keeps the theme and who is signed in. */}
        <ErrorBoundary fallback={(_error, retry) => <Crash onRetry={retry} />}>
          <Router routes={routes} notFound={<NotFound />} />
        </ErrorBoundary>
      </SessionProvider>
    </ThemeProvider>
  );
}
