import { fireEvent, screen } from '@testing-library/react';
import type { UserEvent } from '@testing-library/user-event';

/** jsdom never loads images, so tell the panes how big their pictures "are" and fire the load event. */
export function loadPaneImages(width = 320, height = 240, container: ParentNode = document): void {
  for (const image of container.querySelectorAll<HTMLImageElement>('.pane-hit img')) {
    Object.defineProperty(image, 'naturalWidth', { configurable: true, value: width });
    Object.defineProperty(image, 'naturalHeight', { configurable: true, value: height });
    fireEvent.load(image);
  }
}

export async function openSample(user: UserEvent, title: string): Promise<void> {
  await user.click(await screen.findByRole('button', { name: new RegExp(`^Open .${title}`) }));
}

export async function goTo(user: UserEvent, tab: string): Promise<void> {
  await user.click(screen.getByRole('button', { name: tab }));
}

/** Open a still-image sample and wait until its first (identity) result is on screen. */
export async function openImage(user: UserEvent, title = 'Shapes on a gradient'): Promise<void> {
  await openSample(user, title);
  await screen.findByRole('button', { name: /^Source\./ });
  loadPaneImages();
}
