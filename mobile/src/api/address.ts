const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1']);

export type AddressResult = { ok: true; url: string } | { ok: false; reason: string };

/**
 * Turns what the owner typed into the address of their Mac.
 *
 * Plain http is only for this device itself, because everything sent includes
 * the token. Anything beyond a host and port is refused: a path or a password in
 * the address is far more likely to be a mistake than a setup we support.
 */
export function parseAddress(typed: string): AddressResult {
  const text = typed.trim();
  if (text === '') return refuse('Enter the address of your Mac.');
  let url: URL;
  try {
    url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `https://${text}`);
  } catch {
    return refuse('This is not a valid address.');
  }
  if (url.username !== '' || url.password !== '') {
    return refuse('Leave out the user name and password.');
  }
  if ((url.pathname !== '/' && url.pathname !== '') || url.search !== '' || url.hash !== '') {
    return refuse('Enter only the start of the address, without a path.');
  }
  if (url.protocol === 'http:' && !LOCAL_HOSTS.has(url.hostname)) {
    return refuse('The address must start with https:// so that nobody can read the connection.');
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    return refuse('The address must start with https://.');
  }
  return { ok: true, url: `${url.protocol}//${url.host}` };
}

function refuse(reason: string): AddressResult {
  return { ok: false, reason };
}
