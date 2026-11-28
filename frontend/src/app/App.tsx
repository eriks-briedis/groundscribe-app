import { Router } from './router';
import { NotFound, routes } from './routes';
import { SessionProvider } from './session';
import { ThemeProvider } from './theme';

export function App() {
  return (
    <ThemeProvider>
      <SessionProvider>
        <Router routes={routes} notFound={<NotFound />} />
      </SessionProvider>
    </ThemeProvider>
  );
}
