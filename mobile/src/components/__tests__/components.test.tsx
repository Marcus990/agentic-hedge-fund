import { render, screen, userEvent } from '@testing-library/react-native';

import { AccountProvider } from '@/accounts';
import { fakeServices } from '@/testing/fake-services';

import { Button } from '../Button';
import { Notice } from '../Notice';
import { Screen } from '../Screen';

describe('Screen', () => {
  const show = (mode?: 'live') =>
    render(
      <AccountProvider saved={fakeServices().chosenAccount}>
        <Screen title="Welcome" mode={mode}>
          {null}
        </Screen>
      </AccountProvider>,
    );

  test('says that the practice account holds paper money', async () => {
    await show();
    expect(await screen.findByText('Paper money')).toBeOnTheScreen();
    expect(screen.getByRole('header', { name: 'Welcome' })).toBeOnTheScreen();
  });

  test('follows the order and not the chosen account when it is about one order', async () => {
    await show('live');
    expect(await screen.findByText('Real money')).toBeOnTheScreen();
    expect(screen.queryByText('Paper money')).toBeNull();
  });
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
