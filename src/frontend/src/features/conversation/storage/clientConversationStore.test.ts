import { ClientConversationStore } from "./clientConversationStore";

class MockBroadcastChannel {
  static channels: MockBroadcastChannel[] = [];
  listeners = new Set<(event: MessageEvent) => void>();
  messages: unknown[] = [];

  constructor(public name: string) {
    MockBroadcastChannel.channels.push(this);
  }

  postMessage(message: unknown) {
    this.messages.push(message);
    for (const channel of MockBroadcastChannel.channels) {
      if (channel.name === this.name && channel !== this) {
        for (const listener of channel.listeners) {
          listener({ data: message } as MessageEvent);
        }
      }
    }
  }

  addEventListener(_type: string, listener: EventListener) {
    this.listeners.add(listener as (event: MessageEvent) => void);
  }

  removeEventListener(_type: string, listener: EventListener) {
    this.listeners.delete(listener as (event: MessageEvent) => void);
  }

  close() {}
}

const createStore = (now = () => 1_700_000_000_000) =>
  new ClientConversationStore({
    storage: window.localStorage,
    sessionStorage: window.sessionStorage,
    now,
    ttlMs: 1000,
    broadcastChannelFactory: (name) =>
      new MockBroadcastChannel(name) as unknown as BroadcastChannel,
    windowRef: window,
  });

describe("ClientConversationStore", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    MockBroadcastChannel.channels = [];
  });

  it("uses the virtual flow id as the default session id", () => {
    const store = createStore();

    expect(store.getSessions("virtual-flow-1")).toEqual([
      expect.objectContaining({
        id: "virtual-flow-1",
        title: "Default Session",
        isDefault: true,
      }),
    ]);
  });

  it("creates a session when appending a message", () => {
    const store = createStore();

    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      text: "Hello",
    });

    expect(store.getMessages("virtual-flow-1", "virtual-flow-1")).toEqual([
      expect.objectContaining({
        id: "message-1",
        sessionId: "virtual-flow-1",
      }),
    ]);
    expect(store.getSessions("virtual-flow-1")[0]).toEqual(
      expect.objectContaining({ messageCount: 1 }),
    );
  });

  it("uses the stable session id as the fallback title for old renamed sessions", () => {
    const store = createStore();

    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      sessionId: "legacy-renamed-session",
      text: "Hello",
    });

    expect(store.getSessions("virtual-flow-1")).toContainEqual(
      expect.objectContaining({
        id: "legacy-renamed-session",
        title: "legacy-renamed-session",
      }),
    );
  });

  it("renames only the display title and keeps the session id stable", () => {
    const store = createStore();

    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      sessionId: "custom-session",
      text: "Hello",
    });
    store.setSessionTitle("virtual-flow-1", "custom-session", "Renamed");

    expect(store.getSessions("virtual-flow-1")).toContainEqual(
      expect.objectContaining({ id: "custom-session", title: "Renamed" }),
    );
    expect(store.getMessages("virtual-flow-1", "custom-session")[0]).toEqual(
      expect.objectContaining({ sessionId: "custom-session" }),
    );
  });

  it("deletes a session's messages and title metadata", () => {
    const store = createStore();

    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      sessionId: "custom-session",
      text: "Hello",
    });
    store.setSessionTitle("virtual-flow-1", "custom-session", "Temporary");
    store.deleteSession("virtual-flow-1", "custom-session");

    expect(store.getMessages("virtual-flow-1", "custom-session")).toEqual([]);
    expect(store.getSessions("virtual-flow-1")).not.toContainEqual(
      expect.objectContaining({ id: "custom-session" }),
    );
  });

  it("expires stale records using the configured TTL", () => {
    let now = 10_000;
    const store = createStore(() => now);

    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      text: "Hi",
    });
    now = 11_001;

    expect(store.getMessages("virtual-flow-1", "virtual-flow-1")).toEqual([]);
    expect(store.getSessions("virtual-flow-1")).toEqual([
      expect.objectContaining({
        id: "virtual-flow-1",
        title: "Default Session",
      }),
    ]);
  });

  it("migrates legacy sessionStorage simple array message data", () => {
    window.sessionStorage.setItem(
      "virtual-flow-1",
      JSON.stringify([{ id: "legacy-1", text: "Legacy message" }]),
    );
    const store = createStore();

    expect(store.getMessages("virtual-flow-1", "virtual-flow-1")).toEqual([
      expect.objectContaining({
        id: "legacy-1",
        text: "Legacy message",
        sessionId: "virtual-flow-1",
      }),
    ]);
  });

  it("increments revision for same-count message updates and metadata mutations", () => {
    const store = createStore();

    expect(store.getRevision("virtual-flow-1")).toBe(0);
    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      text: "draft",
      streaming: true,
    });
    expect(store.getRevision("virtual-flow-1")).toBe(1);

    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      text: "draft plus delta",
      streaming: true,
    });
    expect(store.getRevision("virtual-flow-1")).toBe(2);

    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      text: "final",
      streaming: false,
    });
    expect(store.getRevision("virtual-flow-1")).toBe(3);

    store.setSessionTitle("virtual-flow-1", "virtual-flow-1", "Renamed");
    expect(store.getRevision("virtual-flow-1")).toBe(4);

    store.removeMessage("virtual-flow-1", "message-1");
    expect(store.getRevision("virtual-flow-1")).toBe(5);
  });

  it("does not increment revision for no-op remove, delete, or rename", () => {
    const store = createStore();

    store.removeMessage("virtual-flow-1", "missing");
    store.deleteSession("virtual-flow-1", "missing");
    store.setSessionTitle(
      "virtual-flow-1",
      "virtual-flow-1",
      "Default Session",
    );

    expect(store.getRevision("virtual-flow-1")).toBe(0);
  });

  it("notifies subscribers through BroadcastChannel", () => {
    const store = createStore();
    const callback = jest.fn();

    const unsubscribe = store.subscribe("virtual-flow-1", callback);
    store.appendOrUpdateMessage("virtual-flow-1", {
      id: "message-1",
      text: "Hi",
    });

    expect(callback).toHaveBeenCalledTimes(1);
    unsubscribe();
  });

  it("notifies subscribers through storage events", () => {
    const store = new ClientConversationStore({
      storage: window.localStorage,
      sessionStorage: window.sessionStorage,
      broadcastChannelFactory: undefined,
      windowRef: window,
    });
    const callback = jest.fn();

    const unsubscribe = store.subscribe("virtual-flow-1", callback);
    window.dispatchEvent(
      new StorageEvent("storage", {
        key: "langflow:conversation:flow:virtual-flow-1",
      }),
    );

    expect(callback).toHaveBeenCalledTimes(1);
    unsubscribe();
  });
});
