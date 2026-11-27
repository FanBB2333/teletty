export const englishLabels = {
  loading: 'Loading…',
  empty: 'No terminal output yet.',
  screen: 'Terminal contents',
  typeHint: 'Click the screen to type into the terminal',
  reading: 'Reading…',
  unread: 'Could not read the screen. Open the terminal to try again.',
  noTerminals: 'No terminals yet.',
  open: 'Open',
  openTerminal: 'Open this terminal',
  choices: 'Available answers',
  shortcut: (number: number) => String(number),
  promptTitle: 'Terminal prompt',
  dismiss: 'Answer later',
  error: (error: unknown) => error instanceof Error ? error.message : String(error),
};
export type TerminalLabels = typeof englishLabels;
export type Labels = Partial<TerminalLabels>;
