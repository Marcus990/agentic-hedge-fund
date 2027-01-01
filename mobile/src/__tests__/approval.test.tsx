import { act, fireEvent, screen, userEvent } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';
import { Alert } from 'react-native';

import { KeyVaultError } from '@/signing';
import { fakeServices } from '@/testing/fake-services';
import { NONCE, order, orderChallenge, ticket } from '@/testing/fixtures';

let mockServices: ReturnType<typeof fakeServices>;
jest.mock('@/services', () => ({
  get services() {
    return mockServices;
  },
}));

const TICKET = `/v1/tickets/${order.id}`;
const CHALLENGE = `POST ${TICKET}/challenge`;
const APPROVE = `POST ${TICKET}/approve`;
const SKIP = `POST ${TICKET}/skip`;
const READ = `GET ${TICKET}`;

const approveButton = () => screen.findByRole('button', { name: 'Approve with Face ID' });
const pressApprove = async () => userEvent.press(await approveButton());

beforeEach(() => {
  mockServices = fakeServices();
  mockServices.mac
    .on('GET /v1/today', { body: { ideas: [], kill_switch_is_on: false, latest_run: null } })
    .on(CHALLENGE, { status: 201, body: orderChallenge() });
});

async function openOrder() {
  await renderRouter('./src/app', { initialUrl: `/order/${order.id}` });
  return mockServices;
}

test('shows the order from the challenge, signs it and reports the result', async () => {
  const { mac, vault } = await openOrder();
  let sent: unknown;
  mac.on(APPROVE, ({ body }) => {
    sent = body;
    return { body: ticket({ state: 'submitted' }) };
  });
  expect(await screen.findByText('Buy 10 shares of ACME')).toBeOnTheScreen();
  expect(screen.getByLabelText(/Limit price: US\$42.50 a share/)).toBeOnTheScreen();
  expect(screen.getByLabelText(/Total, at most: US\$425.00/)).toBeOnTheScreen();
  expect(screen.getByLabelText(/Open until: Mon.*4:00/)).toBeOnTheScreen();
  expect(screen.getByText(/Paper trading ·/)).toBeOnTheScreen();

  await pressApprove();
  expect(await screen.findByText('Sent')).toBeOnTheScreen();
  expect(sent).toEqual({ nonce: NONCE, signature: 'signature' });
  const [message, prompt] = vault.sign.mock.calls[0]!;
  expect(new TextDecoder().decode(message)).toContain(`order-approval\n${NONCE}\n${order.id}`);
  expect(prompt).toBe('Approve buying 10 shares of ACME with practice money');
});

test.each([
  [
    'the order does not match its digest',
    { ...orderChallenge(), order: { ...order, quantity: 99 } },
  ],
  ['the total is wrong', orderChallenge(order, '42.5')],
  [
    'it is about another order',
    orderChallenge({ ...order, id: '77777777-7777-4777-8777-777777777777' }),
  ],
])('shows nothing to approve when %s', async (_, body) => {
  mockServices.mac.on(CHALLENGE, { status: 201, body });
  await openOrder();
  expect(await screen.findByText(/do not match each other/)).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Approve with Face ID' })).toBeNull();
});

test('after a lost answer it reads the order and never approves twice', async () => {
  const { mac } = await openOrder();
  mac.on(APPROVE, new Error('connection lost')).on(READ, { body: ticket({ state: 'approved' }) });
  await pressApprove();
  expect(await screen.findByText('Approved, result not known yet')).toBeOnTheScreen();
  mac.on(READ, { body: ticket({ state: 'submitted' }) });
  await userEvent.press(screen.getByRole('button', { name: 'Check again' }));
  expect(await screen.findByText('Sent')).toBeOnTheScreen();
  expect(mac.count(APPROVE)).toBe(1);
});

test('two quick taps ask for Face ID once', async () => {
  const { mac, vault } = await openOrder();
  mac.on(APPROVE, { body: ticket({ state: 'submitted' }) });
  const button = await approveButton();
  await act(async () => {
    await Promise.all([fireEvent.press(button), fireEvent.press(button)]);
  });
  expect(await screen.findByText('Sent')).toBeOnTheScreen();
  expect(vault.sign).toHaveBeenCalledTimes(1);
});

test('says that the result is unknown while the Mac cannot be reached', async () => {
  const { mac } = await openOrder();
  mac.on(APPROVE, new Error('lost')).on(READ, new Error('lost'));
  await pressApprove();
  expect(await screen.findByText('Result not known')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: /Approve/ })).toBeNull();
  mac.on(READ, { body: ticket() });
  await userEvent.press(screen.getByRole('button', { name: 'Check the order' }));
  expect(await screen.findByText('Your approval did not arrive')).toBeOnTheScreen();
  await userEvent.press(screen.getByRole('button', { name: 'Review again' }));
  expect(await approveButton()).toBeOnTheScreen();
  expect(mac.count(CHALLENGE)).toBe(2); // the first one can no longer be used
});

test('cancelling Face ID sends nothing', async () => {
  const { mac, vault } = await openOrder();
  vault.sign.mockRejectedValueOnce(new KeyVaultError('cancelled'));
  await pressApprove();
  expect(await screen.findByText(/Face ID was cancelled/)).toBeOnTheScreen();
  expect(await approveButton()).toBeEnabled();
  expect(mac.count(APPROVE)).toBe(0);
});

test('without Face ID, approving is off and explained', async () => {
  mockServices.vault.isAvailable.mockReturnValue(false);
  await openOrder();
  expect(await approveButton()).toBeDisabled();
  expect(screen.getByText('Approvals are off')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Skip' })).toBeEnabled();
});

test('changed content has to be reviewed again', async () => {
  const { mac } = await openOrder();
  const button = await approveButton();
  const changed = { ...order, quantity: 5 };
  mac
    .refuse(APPROVE, 409, 'challenge_mismatch', 'The details changed since you saw them.')
    .on(CHALLENGE, { status: 201, body: orderChallenge(changed, '212.5') });
  await userEvent.press(button);
  expect(await screen.findByText('Buy 5 shares of ACME')).toBeOnTheScreen();
  expect(screen.getByText('The details changed since you saw them.')).toBeOnTheScreen();
  expect(mac.count(APPROVE)).toBe(1);
});

test('after two minutes the details are loaded again before Face ID', async () => {
  const { mac, vault } = await openOrder();
  await approveButton();
  const later = Date.now() + 120_000;
  const clock = jest.spyOn(Date, 'now').mockReturnValue(later);
  await pressApprove();
  expect(await screen.findByText(/details were loaded again/)).toBeOnTheScreen();
  expect(vault.sign).not.toHaveBeenCalled();
  expect(mac.count(CHALLENGE)).toBe(2);
  clock.mockRestore();
});

test('an order that expired is shown as expired', async () => {
  mockServices.mac
    .refuse(CHALLENGE, 409, 'ticket_expired')
    .on(READ, { body: ticket({ state: 'expired' }) });
  await openOrder();
  expect(await screen.findByText('Expired')).toBeOnTheScreen();
});

test('explains that the kill switch stops approvals', async () => {
  mockServices.mac.refuse(CHALLENGE, 409, 'kill_switch_on', 'The kill switch is on.');
  await openOrder();
  expect(await screen.findByText('The kill switch is on.')).toBeOnTheScreen();
});

test('shows why an approved order was stopped', async () => {
  const { mac } = await openOrder();
  mac.on(APPROVE, { body: ticket({ state: 'rejected', reasons: ['Too many trades this week.'] }) });
  await pressApprove();
  expect(await screen.findByText(/Too many trades this week/)).toBeOnTheScreen();
});

describe('skipping', () => {
  async function confirmSkip() {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    await userEvent.press(await screen.findByRole('button', { name: 'Skip' }));
    const buttons = alert.mock.calls[0]?.[2];
    await act(async () => buttons?.find(({ text }) => text === 'Skip')?.onPress?.());
  }

  test('asks first, then closes the order without Face ID', async () => {
    const { mac, vault } = await openOrder();
    mac.on(SKIP, { body: ticket({ state: 'skipped' }) });
    await confirmSkip();
    expect(await screen.findByText('Skipped')).toBeOnTheScreen();
    expect(vault.sign).not.toHaveBeenCalled();
  });

  test('says when it cannot be confirmed', async () => {
    const { mac } = await openOrder();
    mac.on(SKIP, new Error('lost')).on(READ, new Error('lost'));
    await confirmSkip();
    expect(await screen.findByText('Not skipped')).toBeOnTheScreen();
    expect(mac.count(SKIP)).toBe(1);
  });
});
