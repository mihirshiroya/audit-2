interface CardProps {
  children: React.ReactNode;
  className?: string;
}

export const Card: React.FC<CardProps> = ({ children, className = '' }) => {
  return (
    <div className={`rounded-xl border border-border bg-card p-5 sm:p-6 ${className}`}>
      {children}
    </div>
  );
};