/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_PATH?: string;
  readonly VITE_USE_MOCK?: string;
  readonly VITE_ADMIN_URL?: string;
  // [NEW] 'true' 면 메인 화면에 멀티턴 대화 페이지 바로가기 버튼 표시. 백엔드는 backend.app_conversation:app (KOS-63)
  readonly VITE_CONVERSATION_API?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

// plotly.js-dist-min 은 타입을 제공하지 않아 이 앱에서 쓰는 함수만 선언합니다.
declare module 'plotly.js-dist-min' {
  const Plotly: {
    newPlot(element: HTMLElement, data: unknown[], layout?: Record<string, unknown>, config?: Record<string, unknown>): Promise<unknown>;
    purge(element: HTMLElement): void;
    downloadImage(element: HTMLElement, options: Record<string, unknown>): Promise<unknown>;
  };
  export default Plotly;
}
