import { NativeTabs } from 'expo-router/native-tabs';

import { FONT, useColors } from '@/theme';

export default function TabLayout() {
  const { accent } = useColors();
  return (
    <NativeTabs tintColor={accent} labelStyle={{ fontFamily: FONT }}>
      <NativeTabs.Trigger name="index">
        <NativeTabs.Trigger.Label>Home</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf="house.fill" />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="research">
        <NativeTabs.Trigger.Label>Research</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf="chart.bar.fill" />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="activity">
        <NativeTabs.Trigger.Label>Activity</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf="clock.fill" />
      </NativeTabs.Trigger>
    </NativeTabs>
  );
}
