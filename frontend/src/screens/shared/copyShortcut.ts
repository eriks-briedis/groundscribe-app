/** The browser's own word for the platform; `userAgentData` is where it is going, `platform` where it still is. */
function platformName(): string {
  const { userAgentData, platform } = navigator as Navigator & { userAgentData?: { platform?: string } };
  return userAgentData?.platform ?? platform ?? '';
}

/** What to press to copy selected text: ⌘C on Apple platforms, Ctrl+C elsewhere. */
export function copyShortcut(): string {
  return /mac|iphone|ipad|ipod/i.test(platformName()) ? '⌘C' : 'Ctrl+C';
}
