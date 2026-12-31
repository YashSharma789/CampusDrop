import React, { useEffect, useState } from "react";
import {
  Alert,
  ScrollView,
  Text,
  View,
  TextInput,
  Pressable,
  StyleSheet,
  Modal,
  RefreshControl,
  Linking,
} from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { StatusBar } from "expo-status-bar";
import { SvgXml } from "react-native-svg";
import { toByteArray } from "base64-js";

const host = (process.env.EXPO_PUBLIC_CAMPUS_URL || "").replace(/\/+$/, "");
async function api(action, data, key) {
  if (!host || (!__DEV__ && !host.startsWith("https://")))
    throw Error(
      "Set EXPO_PUBLIC_CAMPUS_URL to the campus HTTPS address and restart Expo.",
    );
  const r = await fetch(
    host + "/api/" + action,
    data
      ? {
          method: "POST",
          headers: {
            Authorization: key || "",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(data),
        }
      : {},
  );
  const j = await r.json();
  if (!r.ok)
    throw Object.assign(Error(j.detail || "Please try again."), {
      status: r.status,
      retry: Number(r.headers.get("Retry-After")),
    });
  return j;
}
function Button({ title, onPress, secondary = false }) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      style={({ pressed }) => [
        s.btn,
        secondary && s.alt,
        pressed && { opacity: 0.6 },
      ]}
    >
      <Text
        style={{ color: secondary ? "#bcd4ff" : "#101f48", fontWeight: "700" }}
      >
        {title}
      </Text>
    </Pressable>
  );
}
function Field({ hint, set, value, secret }) {
  return (
    <TextInput
      accessibilityLabel={hint}
      autoCapitalize="none"
      autoCorrect={false}
      secureTextEntry={secret}
      style={s.field}
      value={value}
      onChangeText={set}
      placeholder={hint}
      placeholderTextColor="#b5c7e3"
    />
  );
}
function Copy({ children }) {
  return <Text style={s.copy}>{children}</Text>;
}
function Head({ children }) {
  return <Text style={s.title}>{children}</Text>;
}
function Pass({ pass, close }) {
  const [time, tick] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const left = pass.valid - Math.floor(time / 1000);
  return (
    <Modal onRequestClose={close}>
      <View
        style={[
          s.screen,
          {
            alignItems: "center",
            justifyContent: "center",
            padding: 24,
            gap: 20,
          },
        ]}
      >
        <Head>Pickup pass</Head>
        {left > 0 ? (
          <>
            <View style={{ backgroundColor: "white" }}>
              <SvgXml
                width={240}
                height={240}
                xml={Array.from(toByteArray(pass.qr), (c) =>
                  String.fromCharCode(c),
                ).join("")}
              />
            </View>
            <Head>{pass.code}</Head>
            <Copy>Show your campus ID • {left}s left</Copy>
          </>
        ) : (
          <Copy>Expired. Request another pass.</Copy>
        )}
        <Button title="Close" onPress={close} />
      </View>
    </Modal>
  );
}
export default function App() {
  return (
    <SafeAreaProvider>
      <Home />
    </SafeAreaProvider>
  );
}
function Home() {
  const [activating, setActivating] = useState(false),
    [code, setCode] = useState("");
  const [cfg, config] = useState(),
    [key, session] = useState(""),
    [state, update] = useState(),
    [busy, working] = useState(false),
    [error, message] = useState(""),
    [id, user] = useState(""),
    [password, pw] = useState(""),
    [pass, show] = useState(),
    [form, edit] = useState(),
    [carrier, shop] = useState(""),
    [tracking, track] = useState(""),
    [eta, date] = useState(""),
    [friend, student] = useState("");
  const [locks, setLocks] = useState({});
  const [clock, tick] = useState(Date.now());
  const until = activating ? 0 : locks[id.trim().toUpperCase()] || 0;
  const remaining = Math.max(0, Math.ceil((until - clock) / 1000));
  useEffect(() => {
    tick(Date.now());
    if (!until || until <= Date.now()) return;
    const timer = setInterval(() => {
      tick(Date.now());
      if (until <= Date.now()) clearInterval(timer);
    }, 500);
    return () => clearInterval(timer);
  }, [until]);
  function reset() {
    session("");
    update(null);
    show(null);
    edit(null);
    pw("");
    user("");
    student("");
    shop("");
    track("");
    date("");
  }
  async function run(fn) {
    if (busy) return;
    working(true);
    message("");
    try {
      await fn();
    } catch (e) {
      if (e.status === 401 && state) reset();
      if (e.retry > 0) return;
      message(e.message);
      Alert.alert("CampusDrop", e.message);
    } finally {
      working(false);
    }
  }
  const setup = () => run(async () => config(await api("config")));
  useEffect(() => {
    setup();
  }, []);
  async function login(data) {
    if (!data || remaining) return;
    const k = (await api(
        activating ? "signup" : "login",
        activating ? { ...data, code } : data,
    ).catch((err) => {
      pw("");
      if (!activating && err.retry > 0) {
        tick(Date.now());
        setLocks((old) => ({ ...old, [data.id.trim().toUpperCase()]: Date.now() + err.retry * 1000 }));
      }
      throw err;
    })).token;
    setLocks({});
    setActivating(false);
    setCode("");
    const view = await api("state", {}, k);
    if (view.user.role !== "student") {
      await api("logout", {}, k);
      throw Error("Use the website for the staff dashboard.");
    }
    session(k);
    update(view);
    pw("");
  }
  async function refresh() {
    const next = await api("state", {}, key);
    update(next);
    if (
      pass &&
      !next.parcels.some(
        (p) =>
          p.id === pass.id &&
          p.status === "READY" &&
          (p.owner === next.user.id
            ? !p.friend
            : p.friend === next.user.id && p.accepted),
      )
    )
      show(null);
  }
  useEffect(() => {
    if (!key || busy) return;
    let valid = true;
    const t = setInterval(async () => {
      try {
        const next = await api("state", {}, key);
        if (valid) {
          update(next);
          message("");
        }
      } catch (e) {
        if (valid) {
          if (e.status === 401 && state) reset();
      if (e.retry > 0) return;
          message(e.message);
        }
      }
    }, 15000);
    return () => {
      valid = false;
      clearInterval(t);
    };
  }, [key, busy]);
  useEffect(() => {
    if (
      pass &&
      !state?.parcels.some(
        (p) =>
          p.id === pass.id &&
          p.status === "READY" &&
          (p.owner === state.user.id
            ? !p.friend
            : p.friend === state.user.id && p.accepted),
      )
    )
      show(null);
  }, [state, pass]);
  function send(a, d) {
    return run(async () => {
      await api(a, d, key);
      edit(null);
      await refresh();
    });
  }
  const open = (e) => {
    shop(e.carrier || "");
    track(e.tracking || "");
    date(e.eta || "");
    student("");
    edit(e);
  };
  const parcel = (p) => {
    const own = p.owner === state.user.id,
      ready = p.status === "READY",
      d = { id: p.id, delegation: p.delegation };
    return (
      <View style={s.card} key={p.id}>
        <Text style={s.label}>
          {p.status} / {p.point}
        </Text>
        <Head>{p.carrier}</Head>
        <Copy>{own ? p.tracking : "For " + p.ownerName}</Copy>
        {p.friend && ready && (
          <Copy>
            {p.accepted ? "Authorized" : "Request pending"} · {p.friendName} ·
            until {new Date(p.expires * 1000).toLocaleTimeString()}
          </Copy>
        )}
        {ready && ((own && !p.friend) || (!own && p.accepted)) ? (
          <Button
            title="Show pickup QR"
            onPress={() =>
              run(async () =>
                show({ ...(await api("pass", d, key)), id: p.id }),
              )
            }
          />
        ) : null}
        {ready && own && !p.friend && (
          <Button
            secondary
            title="Authorize a friend"
            onPress={() => open({ invite: p.id })}
          />
        )}
        {ready && p.friend && own ? (
          <Button
            secondary
            title="Revoke authorization"
            onPress={() => send("revoke", d)}
          />
        ) : null}
        {ready && !own && !p.accepted && (
          <Button title="Accept pickup" onPress={() => send("accept", d)} />
        )}
        {ready && !own && (
          <Button
            secondary
            title={p.accepted ? "Withdraw" : "Decline"}
            onPress={() => send("decline", d)}
          />
        )}
      </View>
    );
  };
  const items = state?.parcels.filter((p) => !p.collected && !p.returned) || [];
  return (
    <SafeAreaView style={s.screen}>
      <StatusBar style="light" />
      <ScrollView
        keyboardShouldPersistTaps="handled"
        automaticallyAdjustKeyboardInsets
        contentContainerStyle={s.page}
        refreshControl={
          key ? (
            <RefreshControl
              refreshing={busy}
              onRefresh={() => run(refresh)}
              tintColor="#ffd690"
            />
          ) : undefined
        }
      >
        <Text style={s.logo}>
          Campus<Text style={{ color: "#ffd690" }}>Drop</Text>
        </Text>
        <Text style={s.label}>{cfg?.university || "STUDENT PORTAL"}</Text>
        {error ? <Copy>{error}</Copy> : null}
        {!cfg ? (
          <Button title={busy ? "Connecting…" : "Reconnect"} onPress={setup} />
        ) : !key ? (
          <View style={s.card}>
            <Head>Student sign-in</Head>
            {cfg.accounts.length ? (
              cfg.accounts
                .filter((a) => a[2] === "student")
                .map((a) => (
                  <Button
                    key={a[0]}
                    title={a[1]}
                    onPress={() => run(() => login({ id: a[0] }))}
                  />
                ))
            ) : (
              <>
                <Field hint="Campus ID" value={id} set={user} />
                {activating && (
                  <>
                    <Copy>
                      Show your campus ID to an administrator for a 15-minute
                      code.
                    </Copy>
                    <Field
                      hint="Activation or reset code"
                      value={code}
                      set={setCode}
                    />
                  </>
                )}
                <Field
                  hint={
                    activating ? "New password (6–128 characters)" : "Password"
                  }
                  secret
                  value={password}
                  set={pw}
                />
                {remaining > 0 ? (
                  <Copy>Too many incorrect passwords. Try again in {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}</Copy>
                ) : <Button
                  title={activating ? "Activate and sign in" : "Sign in"}
                  onPress={() => run(() => login({ id, password }))}
                />}
                <Button
                  secondary
                  title={
                    activating
                      ? "Back to sign in"
                      : "Activate account or reset password"
                  }
                  onPress={() => {
                    setActivating(!activating);
                    pw("");
                    setCode("");
                  }}
                />
              </>
            )}
          </View>
        ) : form ? (
          <View style={s.card}>
            {form.invite ? (
              <>
                <Head>Authorize a friend</Head>
                <Field hint="Friend’s campus ID" value={friend} set={student} />
                <Button
                  title="Check friend"
                  onPress={() =>
                    run(async () => {
                      const f = await api("lookup", { student: friend }, key);
                      Alert.alert(
                        "Confirm friend",
                        f.name + " · " + f.id + " for 30 minutes",
                        [
                          { text: "Cancel" },
                          {
                            text: "Authorize",
                            onPress: () =>
                              send("invite", {
                                id: form.invite,
                                student: f.id,
                                minutes: 30,
                              }),
                          },
                        ],
                      );
                    })
                  }
                />
              </>
            ) : (
              <>
                <Head>Expected delivery</Head>
                <Field hint="Store or courier" value={carrier} set={shop} />
                <Field
                  hint="Tracking ID (optional)"
                  value={tracking}
                  set={track}
                />
                <Field hint="YYYY-MM-DD (optional)" value={eta} set={date} />
                <Button
                  title="Save delivery"
                  onPress={() =>
                    send("expect", { carrier, tracking, eta, ref: form.ref })
                  }
                />
                {form.ref && (
                  <Button
                    secondary
                    title="Remove notice"
                    onPress={() => send("cancel_expected", { ref: form.ref })}
                  />
                )}
              </>
            )}
            <Button secondary title="Back" onPress={() => edit(null)} />
          </View>
        ) : (
          <>
            <Head>{state.user.name}</Head>
            <Button title="+ Add expected parcel" onPress={() => open({})} />
            {state.expected.map((e) => (
              <View style={s.card} key={e.ref}>
                <Text style={s.label}>EXPECTED</Text>
                <Head>{e.carrier}</Head>
                <Copy>
                  {[e.eta, e.tracking].filter(Boolean).join(" · ") ||
                    "Waiting for gate confirmation"}
                </Copy>
                <Button secondary title="Edit notice" onPress={() => open(e)} />
              </View>
            ))}
            <Head>At the gate · {items.length}</Head>
            {items.map(parcel)}
            <Head>Recent activity</Head>
            {state.events.slice(0, 5).map((e) => (
              <Copy key={e.id}>{e.msg}</Copy>
            ))}
            <Button
              secondary
              title="Open full website"
              onPress={() => Linking.openURL(host)}
            />
            <Button
              secondary
              title="Sign out"
              onPress={() =>
                run(async () => {
                  try {
                    await api("logout", {}, key);
                  } finally {
                    reset();
                  }
                })
              }
            />
          </>
        )}
      </ScrollView>
      {pass && <Pass pass={pass} close={() => show(null)} />}
    </SafeAreaView>
  );
}
const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: "#0b1637" },
  page: { padding: 22, gap: 16, paddingBottom: 64 },
  logo: {
    color: "#d9e6ff",
    fontSize: 32,
    fontWeight: "800",
    letterSpacing: -1.3,
  },
  title: { color: "#e0edff", fontSize: 21, fontWeight: "700" },
  label: {
    fontSize: 12,
    color: "#efca88",
    letterSpacing: 1.4,
    fontWeight: "600",
  },
  card: {
    padding: 18,
    gap: 13,
    backgroundColor: "#132958",
    borderLeftColor: "#e6bd78",
    borderLeftWidth: 3,
  },
  btn: { backgroundColor: "#ffd690", padding: 15, alignItems: "center" },
  alt: { backgroundColor: "#203d76" },
  copy: { color: "#c5d8fb", lineHeight: 21, fontSize: 15 },
  field: {
    borderColor: "#5773a4",
    borderWidth: 1,
    padding: 14,
    color: "#eff5ff",
  },
});
