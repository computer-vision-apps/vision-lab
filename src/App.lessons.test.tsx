import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { ApiError } from './api/client';
import { makeFakeApi } from './test/fakeApi';
import { openImage, openSample } from './test/helpers';
import { expectNoAxeViolations, renderApp } from './test/render';

const choose = (user: ReturnType<typeof userEvent.setup>, operator: string) =>
  user.selectOptions(screen.getByLabelText('Choose an operation'), operator);

describe('the lessons', () => {
  it('[LES-01] lists the new lessons in their own groups, each with an explanation and a note on real photos', async () => {
    const user = userEvent.setup();
    renderApp();
    await openImage(user);
    const picker = screen.getByLabelText('Choose an operation');
    for (const group of ['Lines and circles (Hough)', 'Keypoints and matching', 'Neural networks']) {
      expect(within(picker).getByRole('group', { name: group })).toBeInTheDocument();
    }
    await choose(user, 'keypoints_homography');
    expect(screen.getByLabelText('Wrong pairs to add')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Fitting method' })).toHaveValue('ransac');
    await user.click(screen.getByText('What is happening?'));
    expect(screen.getByRole('heading', { name: 'On real photos' })).toBeVisible();
    expect(screen.getByText(/Repeating patterns such as bricks or chess squares/)).toBeVisible();
  });

  it('[NN-06] shows the five best classes, the preprocessing steps and the probability sum', async () => {
    const user = userEvent.setup();
    const { container } = renderApp();
    await openImage(user);
    await choose(user, 'nn_classify');
    expect(screen.getByText('This operation has no settings')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText('Finished: Image classification (MobileNetV2).');
    const top = screen.getByRole('table', { name: 'Five best classes' });
    expect(within(top).getAllByRole('row')).toHaveLength(3);
    expect(within(top).getByText('tiger cat')).toBeInTheDocument();
    expect(within(top).getByText('63.49 %')).toBeInTheDocument();
    const steps = screen.getByRole('table', { name: 'Preprocessing step by step (values of the centre pixel)' });
    expect(within(steps).getByText('Mean subtracted, divided by standard deviation')).toBeInTheDocument();
    expect(within(steps).getByText('224 × 224 × 3')).toBeInTheDocument();
    expect(screen.getByText('Sum of all 1000 probabilities')).toBeInTheDocument();
    expect(screen.getByText('Network (ms)')).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it('[NN-06] lists the detections that survive NMS and says whether NumPy and OpenCV agree', async () => {
    const user = userEvent.setup();
    renderApp();
    await openImage(user);
    await choose(user, 'nn_detect');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText('Finished: Object detection (YOLOX-Nano).');
    const table = screen.getByRole('table', { name: '2 objects after NMS' });
    expect(within(table).getByText('stop sign')).toBeInTheDocument();
    expect(within(table).getByText('360.5, 540.75, 89, 82.5')).toBeInTheDocument();
    const agreement = screen.getByText('NumPy NMS keeps the same boxes as OpenCV');
    expect(agreement.nextElementSibling).toHaveTextContent('Yes');
  });

  it('[KPT-04] shows "not available" when no homography could be estimated', async () => {
    const user = userEvent.setup();
    renderApp();
    await openImage(user);
    await choose(user, 'keypoints_homography');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText('Finished: Keypoints and homography.');
    expect(screen.getByText('Corner error against the true answer (px)').nextElementSibling).toHaveTextContent('not available');
    expect(screen.getByText('Within the allowed difference').nextElementSibling).toHaveTextContent('No');
  });

  it('[NN-04] explains how to download a missing model', async () => {
    const user = userEvent.setup();
    const api = makeFakeApi({
      behavior: (request) => (request.operator === 'nn_detect' ? new ApiError('model_missing', { model: 'yolox-nano' }, 503) : 'complete'),
    });
    renderApp({ api });
    await openImage(user);
    await choose(user, 'nn_detect');
    await user.click(screen.getByRole('button', { name: 'Run' }));
    expect(await screen.findByText(/This lesson needs a model that has not been downloaded yet \(yolox-nano\)\. Run python tools\/download_models\.py/)).toBeInTheDocument();
  });

  it('[FLW-03] shows each frame\'s optical-flow numbers in the readout and the table', async () => {
    const user = userEvent.setup();
    const { container } = renderApp();
    await openSample(user, 'Moving disc \\(MP4\\)');
    await screen.findByRole('slider', { name: 'Frame timeline' });
    await choose(user, 'flow_lucas_kanade');
    expect(screen.getByLabelText('Exposure change (%)')).toHaveValue(0);
    await user.click(screen.getByRole('button', { name: 'Run' }));
    await screen.findByText('Finished: Optical flow: tracked points (Lucas–Kanade).');
    const readout = (await screen.findByText('Frame 1 of 20')).closest('div') as HTMLElement;
    expect(within(readout).getByText('Points tracked').nextElementSibling).toHaveTextContent('150');
    expect(within(readout).getByText('Median movement (px)').nextElementSibling).toHaveTextContent('not available');
    await user.click(screen.getByText('Show every frame as a table'));
    const table = screen.getByRole('table', { name: '20 frames kept' });
    expect(within(table).getByRole('columnheader', { name: 'Points lost' })).toBeInTheDocument();
    expect(within(table).getByText('104')).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });
});
