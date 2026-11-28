import { Router } from './router';
import { NotFound, routes } from './routes';
import { ThemeProvider } from './theme';

export function App() {
  return (
    <ThemeProvider>
      <Router routes={routes} notFound={<NotFound />} />
    </ThemeProvider>
  );
}
