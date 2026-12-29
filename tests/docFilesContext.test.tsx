// @vitest-environment jsdom
//
// DocFilesContext: belge sekmesi durumu (açma/kapatma/dirty/onay).
// TDD: bu testler önce başarısız, context oluşturulunca geçer.
import { act, cleanup, renderHook } from "@testing-library/react";
import { type ReactNode } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { DocFilesProvider, useDocFiles } from "../src/lib/docFilesContext";

afterEach(cleanup);

function wrapper({ children }: { children: ReactNode }) {
  return <DocFilesProvider>{children}</DocFilesProvider>;
}

describe("DocFilesContext — dosya açma", () => {
  it("openFile yeni dosyayı ekler ve aktif yapar", () => {
    const { result } = renderHook(() => useDocFiles(), { wrapper });
    act(() => result.current.openFile("/a/b.txt", "b.txt"));
    expect(result.current.files).toHaveLength(1);
    expect(result.current.files[0].path).toBe("/a/b.txt");
    expect(result.current.activePath).toBe("/a/b.txt");
  });

  it("aynı dosya tekrar açılırsa yineleme yok ama yine aktif oluyor", () => {
    const { result } = renderHook(() => useDocFiles(), { wrapper });
    act(() => result.current.openFile("/a/b.txt", "b.txt"));
    act(() => result.current.openFile("/a/c.txt", "c.txt"));
    act(() => result.current.openFile("/a/b.txt", "b.txt")); // tekrar
    expect(result.current.files).toHaveLength(2);
    expect(result.current.activePath).toBe("/a/b.txt");
  });
});

describe("DocFilesContext — dirty ve kapatma", () => {
  it("dirty olmayan sekme onay göstermeden kapanır", () => {
    const { result } = renderHook(() => useDocFiles(), { wrapper });
    act(() => result.current.openFile("/a/b.txt", "b.txt"));
    act(() => result.current.requestClose("/a/b.txt"));
    expect(result.current.files).toHaveLength(0);
    expect(result.current.pendingClose).toBeNull();
  });

  it("dirty sekmede requestClose pendingClose açar, confirmClose kaldırır", () => {
    const { result } = renderHook(() => useDocFiles(), { wrapper });
    act(() => result.current.openFile("/a/b.txt", "b.txt"));
    act(() => result.current.setDirty("/a/b.txt", true));
    act(() => result.current.requestClose("/a/b.txt"));
    expect(result.current.pendingClose).toEqual({ path: "/a/b.txt", name: "b.txt" });
    act(() => result.current.confirmClose());
    expect(result.current.files).toHaveLength(0);
    expect(result.current.pendingClose).toBeNull();
  });

  it("dirty sekmede cancelClose sonrası sekme kalır", () => {
    const { result } = renderHook(() => useDocFiles(), { wrapper });
    act(() => result.current.openFile("/a/b.txt", "b.txt"));
    act(() => result.current.setDirty("/a/b.txt", true));
    act(() => result.current.requestClose("/a/b.txt"));
    act(() => result.current.cancelClose());
    expect(result.current.files).toHaveLength(1);
    expect(result.current.pendingClose).toBeNull();
  });

  it("kapatılınca solundaki sekme aktif oluyor", () => {
    const { result } = renderHook(() => useDocFiles(), { wrapper });
    act(() => result.current.openFile("/a/b.txt", "b.txt"));
    act(() => result.current.openFile("/a/c.txt", "c.txt"));
    act(() => result.current.requestClose("/a/c.txt"));
    expect(result.current.activePath).toBe("/a/b.txt");
  });

  it("tek sekme kapatılınca activePath null", () => {
    const { result } = renderHook(() => useDocFiles(), { wrapper });
    act(() => result.current.openFile("/a/b.txt", "b.txt"));
    act(() => result.current.requestClose("/a/b.txt"));
    expect(result.current.activePath).toBeNull();
  });
});
