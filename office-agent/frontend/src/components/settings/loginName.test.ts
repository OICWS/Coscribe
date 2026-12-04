import { describe, expect, it } from "vitest";
import { loginName } from "./loginName";

describe("loginName", () => {
  it("names a login after its site, as a secret name", () => {
    expect(loginName("oa.example.com", new Set())).toBe("LOGIN_OA_EXAMPLE_COM");
    expect(loginName("mail-1.corp.cn", new Set())).toBe("LOGIN_MAIL_1_CORP_CN");
  });

  it("never takes a name another secret has", () => {
    expect(loginName("oa.example.com", new Set(["LOGIN_OA_EXAMPLE_COM", "LOGIN_OA_EXAMPLE_COM_2"]))).toBe("LOGIN_OA_EXAMPLE_COM_3");
  });

  it("stays within a secret name's 64 characters", () => {
    const name = loginName(`${"a".repeat(80)}.com`, new Set());
    expect(name.length).toBeLessThanOrEqual(64);
    expect(name).toMatch(/^[A-Za-z_][A-Za-z0-9_]*$/);
  });
});
