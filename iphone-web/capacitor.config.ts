import type { CapacitorConfig } from "@capacitor/cli";

const appId = process.env.CAP_APP_ID?.trim() || "com.twosecond.mobile";
const serverUrl = process.env.CAP_SERVER_URL?.trim();

const config: CapacitorConfig = {
  appId,
  appName: "two_second",
  webDir: "dist",
  ...(serverUrl
    ? {
        server: {
          url: serverUrl,
          cleartext: serverUrl.startsWith("http://"),
        },
      }
    : {}),
};

export default config;
