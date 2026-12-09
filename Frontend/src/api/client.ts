import api from './config';
import type { paths } from './schema';

type StaticApiPath = Exclude<Extract<keyof paths, `/api/${string}`>, `${string}{${string}`>;
type JsonResponse = { responses: { 200: { content: { 'application/json': unknown } } } };
type GetPath = {
  [Path in StaticApiPath]: paths[Path]['get'] extends JsonResponse ? Path : never;
}[StaticApiPath];

type GetResponse<Path extends GetPath> = paths[Path]['get'] extends {
  responses: { 200: { content: { 'application/json': infer Body } } };
} ? Body : never;

type GetQuery<Path extends GetPath> = paths[Path]['get'] extends {
  parameters: { query?: infer Query };
} ? Query : never;

export const apiClient = {
  async get<Path extends GetPath>(path: Path, options?: { params?: GetQuery<Path>; signal?: AbortSignal }) {
    const response = await api.get<GetResponse<Path>>(path.slice('/api'.length), options);
    return response.data;
  },
};
