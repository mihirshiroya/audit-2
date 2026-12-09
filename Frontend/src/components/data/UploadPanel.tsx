import { useMutation, useQueryClient } from '@tanstack/react-query';
import { FileSpreadsheet, Upload, X } from 'lucide-react';
import { useState } from 'react';
import { useDropzone, type FileRejection } from 'react-dropzone';
import { datasetsApi, SOURCE_SYSTEMS, type Dataset, type DatasetVersion, type SourceSystem } from '../../api/datasets';
import { queryKeys } from '../../api/queryKeys';
import { formatBytes } from '../../lib/format';
import { Button } from '../primitives/button';

const MAX_FILE_BYTES = 10 * 1024 * 1024;
const fieldClass = 'h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground';

interface UploadPanelProps {
  datasets: Dataset[];
  onUploaded: (version: DatasetVersion) => void;
}

export function UploadPanel({ datasets, onUploaded }: UploadPanelProps) {
  const queryClient = useQueryClient();
  const [files, setFiles] = useState<File[]>([]);
  const [rejected, setRejected] = useState<string[]>([]);
  const [name, setName] = useState('');
  const [sourceSystem, setSourceSystem] = useState<SourceSystem>('generic');
  const [datasetId, setDatasetId] = useState('');
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});

  const onDrop = (accepted: File[], refused: FileRejection[]) => {
    setServerErrors({});
    setFiles(current => {
      const byName = new Map(current.map(file => [file.name, file]));
      for (const file of accepted) byName.set(file.name, file);
      return [...byName.values()].sort((a, b) => a.name.localeCompare(b.name));
    });
    setRejected(refused.map(({ file, errors }) => `${file.name}: ${errors[0]?.message ?? 'Not accepted'}`));
  };

  const { getRootProps, getInputProps, isDragActive, open } = useDropzone({
    onDrop,
    accept: {
      'text/csv': ['.csv'],
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'],
    },
    maxSize: MAX_FILE_BYTES,
    noClick: true,
    noKeyboard: true,
  });

  const upload = useMutation({
    mutationFn: () => datasetsApi.upload({ name: name.trim(), sourceSystem, datasetId: datasetId || undefined, files }),
    onSuccess: async version => {
      setFiles([]);
      setName('');
      setDatasetId('');
      queryClient.setQueryData(queryKeys.datasets.version(version.datasetId, version.id), version);
      await queryClient.invalidateQueries({ queryKey: queryKeys.datasets.list() });
      onUploaded(version);
    },
    onError: (error: unknown) => {
      const errors = (error as { response?: { data?: { errors?: Record<string, string> } } }).response?.data?.errors;
      setServerErrors(errors && typeof errors === 'object' ? errors : {});
    },
  });

  const canSubmit = files.length > 0 && (datasetId || name.trim()) && !upload.isPending;

  return (
    <form
      aria-labelledby="upload-title"
      className="flex flex-col gap-5 rounded-lg border border-border bg-card p-5 sm:p-6"
      onSubmit={event => {
        event.preventDefault();
        if (canSubmit) upload.mutate();
      }}
    >
      <div>
        <h2 id="upload-title" className="text-lg font-semibold tracking-tight">Upload CSV or XLSX files</h2>
        <p className="mt-1 text-sm leading-relaxed text-muted-foreground text-pretty">
          One file per table, named after it: <code className="text-xs">vendors.csv</code>,{' '}
          <code className="text-xs">employees.csv</code>, <code className="text-xs">transactions.csv</code> and the related
          procure-to-pay files. Use one worksheet per XLSX file and format codes as text. Each file can be up to 10 MB.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Add to</span>
          <select value={datasetId} onChange={event => setDatasetId(event.target.value)} className={fieldClass}>
            <option value="">A new dataset</option>
            {datasets.map(dataset => <option key={dataset.id} value={dataset.id}>{dataset.name} (new version)</option>)}
          </select>
        </label>
        {datasetId ? (
          <p className="self-end pb-2.5 text-sm text-muted-foreground">The files become the next version of this dataset.</p>
        ) : (
          <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">
            <span>Dataset name</span>
            <input
              value={name}
              maxLength={200}
              onChange={event => setName(event.target.value)}
              placeholder="FY 2025-26 procure-to-pay"
              className={fieldClass}
            />
          </label>
        )}
        <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground sm:col-span-2">
          <span>Source system</span>
          <select value={sourceSystem} onChange={event => setSourceSystem(event.target.value as SourceSystem)} className={fieldClass}>
            {Object.entries(SOURCE_SYSTEMS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      </div>

      <div
        {...getRootProps()}
        className={`flex flex-col items-center gap-3 rounded-lg border border-dashed px-6 py-8 text-center transition-colors ${
          isDragActive ? 'border-primary bg-primary/5' : 'border-input bg-background'
        }`}
      >
        <input {...getInputProps()} aria-label="CSV or XLSX files" />
        <span className="grid size-11 place-items-center rounded-lg bg-secondary text-secondary-foreground">
          <Upload className="size-5" aria-hidden="true" />
        </span>
        <p className="text-sm font-medium">{isDragActive ? 'Drop the files here' : 'Drag CSV or XLSX files here'}</p>
        <Button type="button" variant="outline" size="sm" onClick={open}>Choose files</Button>
      </div>

      {files.length > 0 && (
        <ul aria-label="Selected files" className="divide-y divide-border rounded-md border border-border">
          {files.map(file => (
            <li key={file.name} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
              <span className="flex min-w-0 items-center gap-2">
                <FileSpreadsheet className="size-4 shrink-0 text-primary" aria-hidden="true" />
                <span className="truncate font-mono text-xs">{file.name}</span>
              </span>
              <span className="flex items-center gap-2">
                <span className="tabular-nums text-xs text-muted-foreground">{formatBytes(file.size)}</span>
                <button
                  type="button"
                  aria-label={`Remove ${file.name}`}
                  onClick={() => setFiles(current => current.filter(item => item !== file))}
                  className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="size-4" aria-hidden="true" />
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}

      {(rejected.length > 0 || Object.keys(serverErrors).length > 0) && (
        <div role="alert" className="rounded-md border border-risk-high/25 bg-risk-high/5 px-4 py-3 text-sm text-risk-high">
          <p className="font-semibold">Some files were not accepted</p>
          <ul className="mt-1 list-disc pl-5 leading-relaxed">
            {rejected.map(message => <li key={message}>{message}</li>)}
            {Object.entries(serverErrors).map(([file, message]) => <li key={file}><span className="font-mono text-xs">{file}</span>: {message}</li>)}
          </ul>
        </div>
      )}

      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          {files.length ? `${files.length} ${files.length === 1 ? 'file' : 'files'} selected` : 'No files selected'}
        </p>
        <Button type="submit" disabled={!canSubmit}>{upload.isPending ? 'Uploading…' : 'Upload files'}</Button>
      </div>
    </form>
  );
}
