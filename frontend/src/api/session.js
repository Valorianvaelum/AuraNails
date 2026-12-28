const ACCESS_TOKEN_KEY = "auranails.accessToken";
const REFRESH_TOKEN_KEY = "auranails.refreshToken";
let epoch = 0;

// Las sesiones anteriores al gate no tienen registro revocable en servidor.
localStorage.removeItem(ACCESS_TOKEN_KEY);
localStorage.removeItem(REFRESH_TOKEN_KEY);

export function getSessionEpoch() {
  return epoch;
}

export function getAccessToken() {
  return sessionStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getRefreshToken() {
  return sessionStorage.getItem(REFRESH_TOKEN_KEY);
}

export function hasSession() {
  return Boolean(getAccessToken() || getRefreshToken());
}

export function saveSession({ access, refresh }) {
  epoch += 1;
  sessionStorage.setItem(ACCESS_TOKEN_KEY, access);
  sessionStorage.setItem(REFRESH_TOKEN_KEY, refresh);
}

export function replaceTokensIfCurrent(expectedEpoch, { access, refresh }) {
  if (expectedEpoch !== epoch || !hasSession() || !access || !refresh) return false;
  sessionStorage.setItem(ACCESS_TOKEN_KEY, access);
  sessionStorage.setItem(REFRESH_TOKEN_KEY, refresh);
  return true;
}

export function clearSession() {
  epoch += 1;
  sessionStorage.removeItem(ACCESS_TOKEN_KEY);
  sessionStorage.removeItem(REFRESH_TOKEN_KEY);
}
