import { render, screen, userEvent } from '@testing-library/react-native';

import { Button } from '../Button';
import { Notice } from '../Notice';
import { Screen } from '../Screen';

test('every screen frame says that this is paper trading', async () => {
  await render(<Screen title="Welcome">{null}</Screen>);
  expect(screen.getByText(/Paper trading/)).toBeOnTheScreen();
  expect(screen.getByRole('header', { name: 'Welcome' })).toBeOnTheScreen();
});

describe('Button', () => {
  test('calls its action once per tap', async () => {
    const onPress = jest.fn();
    await render(<Button label="Skip" onPress={onPress} />);
    await userEvent.press(screen.getByRole('button', { name: 'Skip' }));
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  test.each([{ busy: true }, { disabled: true }])('ignores taps when %j', async (state) => {
    const onPress = jest.fn();
    await render(<Button label="Approve" onPress={onPress} {...state} />);
    const button = screen.getByRole('button', { name: 'Approve' });
    await userEvent.press(button);
    expect(onPress).not.toHaveBeenCalled();
    expect(button).toBeDisabled();
  });
});

test.each(['info', 'caution', 'danger'] as const)(
  'a %s notice explains itself in words',
  async (tone) => {
    await render(
      <Notice tone={tone} title="Kill switch is on">
        Nothing can be approved.
      </Notice>,
    );
    expect(screen.getByText('Kill switch is on')).toBeOnTheScreen();
    expect(screen.getByText('Nothing can be approved.')).toBeOnTheScreen();
  },
);
