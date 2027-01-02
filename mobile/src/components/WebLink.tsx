import { Linking, StyleSheet } from 'react-native';

import { AppText } from './AppText';

interface WebLinkProps {
  label: string;
  url: string;
}

/** Opens a web page. A link of any other kind could open another app, so it stays text. */
export function WebLink({ label, url }: WebLinkProps) {
  const isWebPage = url.startsWith('https://');
  return (
    <AppText
      variant="small"
      tone="muted"
      accessibilityRole={isWebPage ? 'link' : undefined}
      style={isWebPage && styles.link}
      onPress={isWebPage ? () => void Linking.openURL(url).catch(() => undefined) : undefined}
    >
      {label}
    </AppText>
  );
}

const styles = StyleSheet.create({ link: { textDecorationLine: 'underline' } });
