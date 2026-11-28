/** What the brand panel says beside each sign-in and setup form. */
import type { AuthLayoutProps } from '@/app/layouts';

type Panel = Pick<AuthLayoutProps, 'eyebrow' | 'heading' | 'lead' | 'footer'>;

/** The panel a returning or invited person sees: what the product is. */
export const PRODUCT_PANEL: Panel = {
  heading: 'Write freely. Inspect the evidence.',
  lead: 'A writing editor for technical articles that keeps each factual claim next to the source passage it came from, and tells you when the supplied material does not support it.',
  footer: 'Source links and checks help you inspect a draft. They are not a guarantee that it is true.',
};

function FirstRunSteps() {
  return (
    <ol className="auth-steps">
      <li aria-current="step">
        <span className="auth-steps__number">01</span>
        <span>
          Create the administrator <span className="auth-steps__note">(this step)</span>
        </span>
      </li>
      <li>
        <span className="auth-steps__number">02</span>
        <span>Add accounts for the people who will write</span>
      </li>
      <li>
        <span className="auth-steps__number">03</span>
        <span>Each writer connects their own model endpoint</span>
      </li>
    </ol>
  );
}

export const FIRST_RUN_PANEL: Panel = {
  eyebrow: 'First run',
  heading: 'This server has no accounts yet.',
  lead: 'The account you create here becomes the administrator. GroundScribe ships with no default password, and this setup page closes once the account exists.',
  footer: <FirstRunSteps />,
};
