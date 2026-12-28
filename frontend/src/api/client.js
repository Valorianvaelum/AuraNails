import axios from "axios";

import {
  clearSession,
  getAccessToken,
  getRefreshToken,
  getSessionEpoch,
  replaceTokensIfCurrent,
} from "./session.js";

const apiBaseUrl = (import.meta.env.VITE_API_URL || "http://localhost:8001/api").replace(/\/$/, "");

export const apiClient = axios.create({
  baseURL: apiBaseUrl,
  headers: { "Content-Type": "application/json" },
});

let sessionExpiredHandler = () => {};
let refreshInFlight = null;

export function revokeSession(refresh) {
  return axios.post(`${apiBaseUrl}/auth/logout/`, { refresh }, { timeout: 5000 });
}

export function setSessionExpiredHandler(handler) {
  sessionExpiredHandler = handler;
  return () => {
    sessionExpiredHandler = () => {};
  };
}

function expireSession() {
  clearSession();
  sessionExpiredHandler();
}

async function refreshAccessToken(epoch) {
  const refreshToken = getRefreshToken();
  if (!refreshToken || epoch !== getSessionEpoch()) {
    throw new Error("No hay una sesión vigente.");
  }

  if (!refreshInFlight || refreshInFlight.epoch !== epoch) {
    const flight = { epoch };
    flight.promise = axios
      .post(`${apiBaseUrl}/auth/refresh/`, { refresh: refreshToken })
      .then(({ data }) => {
        if (!replaceTokensIfCurrent(epoch, data)) {
          throw new Error("La sesión cambió durante la renovación.");
        }
        return data.access;
      })
      .finally(() => {
        if (refreshInFlight === flight) refreshInFlight = null;
      });
    refreshInFlight = flight;
  }

  return refreshInFlight.promise;
}

apiClient.interceptors.request.use((config) => {
  if (config._retry && config._sessionEpoch !== getSessionEpoch()) {
    throw new Error("La sesión cambió antes de repetir la solicitud.");
  }
  config._sessionEpoch = getSessionEpoch();
  const accessToken = getAccessToken();

  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }

  return config;
});

apiClient.interceptors.response.use(
  (response) => {
    if (response.config._sessionEpoch !== getSessionEpoch()) {
      return Promise.reject(new Error("La sesión cambió durante la solicitud."));
    }
    return response;
  },
  async (error) => {
    const originalRequest = error.config;
    const isAuthRequest = originalRequest?.url?.includes("/auth/login/") || originalRequest?.url?.includes("/auth/refresh/");

    if (error.response?.status !== 401 || !originalRequest || originalRequest._retry || isAuthRequest) {
      return Promise.reject(error);
    }

    if (originalRequest._sessionEpoch !== getSessionEpoch()) return Promise.reject(error);

    if (!getRefreshToken()) {
      expireSession();
      return Promise.reject(error);
    }

    originalRequest._retry = true;

    try {
      const accessToken = await refreshAccessToken(originalRequest._sessionEpoch);
      if (originalRequest._sessionEpoch !== getSessionEpoch()) throw new Error("La sesión cambió.");
      originalRequest.headers = originalRequest.headers || {};
      originalRequest.headers.Authorization = `Bearer ${accessToken}`;
      return apiClient(originalRequest);
    } catch (refreshError) {
      if (originalRequest._sessionEpoch === getSessionEpoch()) expireSession();
      return Promise.reject(refreshError);
    }
  },
);
