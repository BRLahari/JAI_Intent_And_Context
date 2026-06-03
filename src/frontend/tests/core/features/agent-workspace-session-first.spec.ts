import type { APIRequestContext, BrowserContext, Page } from "@playwright/test";
import chatFlow from "../../assets/ChatTest.json";
import { expect, test } from "../../fixtures";

type AuthIdentity = {
  username: string;
  password: string;
  token: string;
  userId?: string;
};

type WorkspaceSession = {
  id: string;
  title: string;
  hasMessages: boolean;
  runId?: string | null;
  status?: string | null;
  isDefault: boolean;
};

type WorkspaceRunSummary = {
  id: string;
  sessionId?: string;
  session_id?: string;
  status: string;
};

const API_HEADERS = (token: string) => ({ Authorization: `Bearer ${token}` });
const DEFAULT_PASSWORD = "langflow";
const DEFAULT_USERNAME = "langflow";

async function login(
  request: APIRequestContext,
  username: string,
  password: string,
): Promise<string> {
  const formData = new URLSearchParams();
  formData.append("username", username);
  formData.append("password", password);

  const response = await request.post("/api/v1/login", {
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    data: formData.toString(),
  });

  expect(response.status()).toBe(200);
  const body = await response.json();
  return body.access_token;
}

async function createTestUser(
  request: APIRequestContext,
  adminToken: string,
  label: string,
): Promise<AuthIdentity> {
  const username = `workspace_${label}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  const password = `Pass_${Math.random().toString(36).slice(2, 10)}_123`;

  const createResponse = await request.post("/api/v1/users/", {
    data: { username, password },
  });
  expect(createResponse.status()).toBe(201);
  const createdUser = await createResponse.json();

  if (!createdUser.is_active) {
    const activateResponse = await request.patch(
      `/api/v1/users/${createdUser.id}`,
      {
        headers: API_HEADERS(adminToken),
        data: { is_active: true },
      },
    );
    expect(activateResponse.status()).toBe(200);
  }

  const token = await login(request, username, password);
  return { username, password, token, userId: createdUser.id };
}

async function deleteTestUser(
  request: APIRequestContext,
  adminToken: string,
  userId?: string,
) {
  if (!userId) return;

  const response = await request.delete(`/api/v1/users/${userId}`, {
    headers: API_HEADERS(adminToken),
  });
  expect([200, 404]).toContain(response.status());
}

async function createPublicFlow(
  request: APIRequestContext,
  token: string,
): Promise<string> {
  const response = await request.post("/api/v1/flows/", {
    headers: API_HEADERS(token),
    data: {
      name: `Agent Workspace Session First ${Date.now()}`,
      description:
        "Public flow for Agent Workspace session-first E2E coverage.",
      data: chatFlow.data,
      access_type: "PUBLIC",
    },
  });

  expect(response.status()).toBe(201);
  const flow = await response.json();
  return flow.id;
}

async function deleteFlow(
  request: APIRequestContext,
  token: string,
  flowId?: string,
) {
  if (!flowId) return;

  const response = await request.delete(`/api/v1/flows/${flowId}`, {
    headers: API_HEADERS(token),
  });
  expect([200, 404]).toContain(response.status());
}

async function attachBrowserIdentity(context: BrowserContext, token: string) {
  await context.addCookies([
    {
      name: "access_token_lf",
      value: token,
      url: "http://localhost:3000",
    },
    {
      name: "auto_login_lf",
      value: "login",
      url: "http://localhost:3000",
    },
  ]);
  await context.addInitScript((accessToken) => {
    window.localStorage.setItem("access_token_lf", accessToken);
    window.localStorage.setItem("auto_login_lf", "login");
  }, token);
}

async function getSharedSessions(
  request: APIRequestContext,
  token: string,
  flowId: string,
): Promise<WorkspaceSession[]> {
  const response = await request.get(
    `/api/v1/workspace/shared/flows/${flowId}/sessions`,
    { headers: API_HEADERS(token) },
  );
  expect(response.status()).toBe(200);
  const body = await response.json();
  return body.items;
}

function selectedWorkspaceSession(page: Page) {
  return page.locator(
    '[data-testid="workspace-session-item"][aria-current="true"]',
  );
}

async function expectSelectedSession(page: Page, title: string) {
  const session = selectedWorkspaceSession(page).filter({ hasText: title });
  await expect(session).toBeVisible({ timeout: 10000 });
  return session;
}

async function startWorkspaceRun(
  page: Page,
  flowId: string,
  prompt: string,
): Promise<WorkspaceRunSummary> {
  const createRunResponsePromise = page.waitForResponse(
    (response) =>
      response
        .url()
        .includes(`/api/v1/workspace/shared/flows/${flowId}/runs`) &&
      response.request().method() === "POST" &&
      response.status() === 200,
  );

  await page.getByTestId("workspace-prompt-input").fill(prompt);
  await page.getByTestId("workspace-prompt-send").click();

  const createRunResponse = await createRunResponsePromise;
  return createRunResponse.json();
}

test(
  "agent workspace creates and persists public shared sessions from the first message",
  { tag: ["@release", "@workspace", "@api", "@database"] },
  async ({ page, context, request, browser }) => {
    const adminToken = await login(request, DEFAULT_USERNAME, DEFAULT_PASSWORD);
    const userA = await createTestUser(request, adminToken, "a");
    const userB = await createTestUser(request, adminToken, "b");
    let flowId: string | undefined;

    try {
      flowId = await createPublicFlow(request, adminToken);
      await attachBrowserIdentity(context, userA.token);

      const initialSessions = await getSharedSessions(
        request,
        userA.token,
        flowId,
      );
      expect(initialSessions).toHaveLength(1);
      expect(initialSessions[0]).toMatchObject({
        title: "Default Session",
        runId: null,
        isDefault: true,
      });

      await page.goto(`/workspace/${flowId}/`);
      await expect(page.getByTestId("agent-workspace-layout-row")).toBeVisible({
        timeout: 30000,
      });

      const defaultSession = await expectSelectedSession(
        page,
        "Default Session",
      );
      await expect(defaultSession).not.toHaveAttribute("data-run-id", /.+/);
      await expect(page.getByTestId("empty-workspace-session")).toBeVisible();

      await page.getByTestId("workspace-new-run-button").click();
      const localSession = await expectSelectedSession(page, "New run");
      await expect(localSession).not.toHaveAttribute("data-run-id", /.+/);
      await expect(page.getByTestId("empty-workspace-session")).toContainText(
        "New run",
      );

      const prompt = `first workspace prompt ${Date.now()}`;
      const run = await startWorkspaceRun(page, flowId, prompt);
      expect(run.id).toBeTruthy();
      expect(run.status).toBe("PENDING");

      await expect
        .poll(
          async () => {
            const sessions = await getSharedSessions(
              request,
              userA.token,
              flowId!,
            );
            return sessions.find((session) => session.runId === run.id);
          },
          { timeout: 15000 },
        )
        .toMatchObject({
          title: "New run",
          runId: run.id,
          status: run.status,
          hasMessages: true,
        });

      const boundSession = await expectSelectedSession(page, "New run");
      await expect(boundSession).toHaveAttribute("data-run-id", run.id);
      await expect(page.getByTestId("workspace-run-detail")).toBeVisible({
        timeout: 10000,
      });
      await expect(page.getByText("run · _8f2c14a")).toBeVisible();

      const renamedTitle = `Renamed workspace session ${Date.now()}`;
      const renameResponsePromise = page.waitForResponse(
        (response) =>
          response
            .url()
            .includes(`/api/v1/workspace/shared/flows/${flowId}/sessions/`) &&
          response.request().method() === "PATCH" &&
          response.status() === 200,
      );
      await page
        .getByRole("button", { name: "Rename session New run" })
        .click();
      await page
        .getByTestId("workspace-session-rename-input")
        .fill(renamedTitle);
      await page.keyboard.press("Enter");
      await renameResponsePromise;

      await expectSelectedSession(page, renamedTitle);
      await page.reload();
      await expect(page.getByTestId("agent-workspace-layout-row")).toBeVisible({
        timeout: 30000,
      });
      await expectSelectedSession(page, "Default Session");
      await expect(
        page
          .getByTestId("workspace-session-item")
          .filter({ hasText: renamedTitle }),
      ).toBeVisible({ timeout: 10000 });

      const persistedAfterReload = await getSharedSessions(
        request,
        userA.token,
        flowId,
      );
      expect(
        persistedAfterReload.some(
          (session) =>
            session.title === renamedTitle && session.runId === run.id,
        ),
      ).toBe(true);

      const deleteResponsePromise = page.waitForResponse(
        (response) =>
          response
            .url()
            .includes(`/api/v1/workspace/shared/flows/${flowId}/sessions/`) &&
          response.request().method() === "DELETE" &&
          response.status() === 204,
      );
      await page
        .getByRole("button", { name: `Delete session ${renamedTitle}` })
        .click();
      await deleteResponsePromise;

      await expectSelectedSession(page, "Default Session");
      await expect(
        page
          .getByTestId("workspace-session-item")
          .filter({ hasText: renamedTitle }),
      ).toHaveCount(0);
      await expect
        .poll(
          async () =>
            (await getSharedSessions(request, userA.token, flowId!)).map(
              (session) => session.title,
            ),
          { timeout: 15000 },
        )
        .toEqual(["Default Session"]);

      const userBContext = await browser.newContext();
      await attachBrowserIdentity(userBContext, userB.token);
      const userBPage = await userBContext.newPage();
      try {
        await userBPage.goto(`http://localhost:3000/workspace/${flowId}/`);
        await expect(
          userBPage.getByTestId("agent-workspace-layout-row"),
        ).toBeVisible({ timeout: 30000 });
        await expectSelectedSession(userBPage, "Default Session");
        await expect(
          userBPage
            .getByTestId("workspace-session-item")
            .filter({ hasText: renamedTitle }),
        ).toHaveCount(0);

        await userBPage.getByTestId("workspace-new-run-button").click();
        const userBRun = await startWorkspaceRun(
          userBPage,
          flowId,
          `user b isolated prompt ${Date.now()}`,
        );
        expect(userBRun.id).toBeTruthy();

        await expect
          .poll(
            async () => {
              const sessions = await getSharedSessions(
                request,
                userB.token,
                flowId!,
              );
              return sessions.some((session) => session.runId === userBRun.id);
            },
            { timeout: 15000 },
          )
          .toBe(true);

        const userASessionsAfterBRun = await getSharedSessions(
          request,
          userA.token,
          flowId,
        );
        expect(
          userASessionsAfterBRun.some(
            (session) => session.runId === userBRun.id,
          ),
        ).toBe(false);
        expect(userASessionsAfterBRun.map((session) => session.title)).toEqual([
          "Default Session",
        ]);
      } finally {
        await userBContext.close();
      }
    } finally {
      await deleteFlow(request, adminToken, flowId);
      await deleteTestUser(request, adminToken, userA.userId);
      await deleteTestUser(request, adminToken, userB.userId);
    }
  },
);
