import { AppText, Card, Screen } from '@/components';

export default function WelcomeScreen() {
  return (
    <Screen title="Welcome">
      <Card>
        <AppText>
          A small team of AI agents studies stocks on your Mac and sometimes brings you an idea.
        </AppText>
        <AppText>
          You decide what happens. Nothing is ordered unless you approve it, and every order uses
          practice money.
        </AppText>
      </Card>
    </Screen>
  );
}
