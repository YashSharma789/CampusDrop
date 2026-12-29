// FCM notification payloads contain only a generic prompt.
self.addEventListener("push", (event) => {
  const payload = event.data?.json()?.notification;
  if (payload)
    event.waitUntil(
      self.registration.showNotification("CampusDrop", {
        body: payload.body,
        icon: "/icon.svg",
      }),
    );
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.openWindow("/"));
});
