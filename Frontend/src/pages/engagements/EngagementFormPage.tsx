import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useParams } from 'react-router-dom';
import { toast } from 'react-toastify';
import { auditsApi, type EngagementInput } from '../../api/audits';
import { queryKeys } from '../../api/queryKeys';
import { EngagementForm } from '../../components/engagements/EngagementForm';
import { ErrorState, PageSkeleton } from '../../components/workspace/Feedback';

export default function EngagementFormPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const organization = useQuery({ queryKey: queryKeys.organization, queryFn: ({ signal }) => auditsApi.organization(signal) });
  const engagement = useQuery({
    queryKey: queryKeys.engagements.detail(id ?? ''),
    queryFn: ({ signal }) => auditsApi.getEngagement(id!, signal),
    enabled: Boolean(id),
  });
  const save = useMutation({
    mutationFn: (values: EngagementInput) => id ? auditsApi.updateEngagement(id, values) : auditsApi.createEngagement(values),
    onSuccess: async saved => {
      queryClient.setQueryData(queryKeys.engagements.detail(saved.id), saved);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.engagements.all }),
        queryClient.invalidateQueries({ queryKey: queryKeys.auditLogs.all }),
      ]);
      toast.success(id ? 'Engagement updated' : 'Engagement created');
      navigate(`/engagements/${saved.id}`);
    },
  });

  const title = id ? 'Edit engagement' : 'New engagement';
  const loading = organization.isPending || (id && engagement.isPending);
  const failed = organization.isError || (id && engagement.isError);

  return (
    <section className="mx-auto flex max-w-4xl flex-col gap-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-balance">{title}</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground text-pretty">
          {id ? 'Changes are recorded in the audit log with their previous values.' : 'The engagement starts in planning. You move it through each stage from its page.'}
        </p>
      </header>
      {loading ? <PageSkeleton label={`Loading ${title.toLowerCase()}`} rows={6} /> :
        failed || !organization.data ? (
          <ErrorState
            title="Unable to load the form"
            onRetry={() => { void organization.refetch(); if (id) void engagement.refetch(); }}
          />
        ) : (
          <EngagementForm
            key={engagement.data?.updatedAt ?? 'new'}
            organization={organization.data}
            engagement={id ? engagement.data : undefined}
            submitLabel={id ? 'Save changes' : 'Create engagement'}
            onSubmit={values => save.mutateAsync(values)}
            onCancel={() => navigate(id ? `/engagements/${id}` : '/engagements')}
          />
        )}
    </section>
  );
}
