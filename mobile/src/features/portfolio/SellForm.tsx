import { router } from 'expo-router';
import { useCallback, useState } from 'react';

import { useAccount } from '@/accounts';
import type { HoldingView, SaleView } from '@/api';
import { AppText, Button, Card, DetailRow, Notice, TextField } from '@/components';
import { money, quantity as shares } from '@/format';
import { useAction } from '@/hooks/use-action';
import { usePairedSession } from '@/session';

const WHOLE_NUMBER = /^[1-9]\d{0,8}$/;

interface SellFormProps {
  symbol: string;
  holding: HoldingView | undefined;
}

/** Asks how many shares to sell. The Mac writes the order, and the order screen approves it. */
export function SellForm({ symbol, holding }: SellFormProps) {
  const { client } = usePairedSession();
  const { account } = useAccount();
  const [amount, setAmount] = useState('');
  const [sale, setSale] = useState<SaleView | null>(null);

  const prepare = useAction(
    useCallback(async () => {
      const text = amount.trim();
      if (!WHOLE_NUMBER.test(text)) throw new Error('Enter a whole number of shares, such as 5.');
      const wanted = Number(text);
      const prepared = await client.prepareSale(account.id, symbol, wanted);
      const { order } = prepared.ticket;
      const isAsked =
        order.account_id === account.id &&
        order.side === 'sell' &&
        order.symbol === symbol &&
        order.quantity === wanted;
      if (!isAsked) {
        throw new Error('Your Mac prepared a different order. Do not approve it.');
      }
      if (prepared.warnings.length === 0) review(prepared);
      else setSale(prepared);
    }, [account.id, amount, client, symbol]),
  );

  if (sale !== null) {
    return (
      <>
        <Notice tone="caution" title="Before you decide">
          {sale.warnings.map((warning) => (
            <AppText key={warning}>• {warning}</AppText>
          ))}
        </Notice>
        <AppText tone="muted">You can still sell. Nothing is sold until you approve it.</AppText>
        <Button label="Review the order" onPress={() => review(sale)} />
        <Button label="Keep my shares" kind="secondary" onPress={() => router.back()} />
      </>
    );
  }
  if (holding === undefined) {
    return (
      <Card>
        <AppText>You do not hold {symbol}.</AppText>
      </Card>
    );
  }
  return (
    <>
      {prepare.error !== null && (
        <Notice tone="danger" title="No order was made">
          {prepare.error}
        </Notice>
      )}
      <Card>
        <DetailRow label="Shares you hold" value={shares(holding.quantity)} />
        {holding.sellable_shares !== Number(holding.quantity) && (
          <DetailRow
            label="Shares you can sell"
            value={shares(String(holding.sellable_shares))}
            explanation="Only whole shares that are not in another order."
          />
        )}
        <DetailRow label="Average price paid" value={money(holding.average_cost)} />
        <DetailRow label="Price in this update" value={money(holding.market_price)} />
        <TextField
          label="Shares to sell"
          value={amount}
          onChangeText={setAmount}
          keyboardType="number-pad"
        />
        <Button
          label="Choose all of them"
          kind="secondary"
          disabled={holding.sellable_shares === 0}
          onPress={() => setAmount(String(holding.sellable_shares))}
        />
      </Card>
      <AppText tone="muted">
        This only prepares the order. You see it in full next, and approve it with Face ID or skip
        it.
      </AppText>
      <Button label="Continue" busy={prepare.isBusy} onPress={prepare.run} />
    </>
  );
}

/** Takes the place of the form, so that going back cannot prepare the order again. */
function review({ ticket }: SaleView) {
  router.replace({ pathname: '/order/[id]', params: { id: ticket.order.id } });
}
