export function getWeakestFundPresentation(score) {
  const value = Number(score)
  if (!Number.isFinite(value) || value < 4.5) {
    return {
      label: 'Needs Attention',
      action: 'Consider switching',
      icon: '⚠️',
      color: '#dc2626',
      scoreColor: '#b91c1c',
      scoreClass: 'text-red-400',
      borderColor: 'rgba(220,38,38,0.25)',
      background: 'linear-gradient(to bottom right, rgba(220,38,38,0.06), rgba(249,115,22,0.06))',
      badgeBackground: 'rgba(220,38,38,0.1)',
      planTitle: 'Review Weakest Fund',
      needsSwitch: true,
    }
  }
  if (value < 6.5) {
    return {
      label: 'Monitor',
      action: 'Review periodically',
      icon: '👀',
      color: '#d97706',
      scoreColor: '#b45309',
      scoreClass: 'text-amber-400',
      borderColor: 'rgba(245,158,11,0.3)',
      background: 'linear-gradient(to bottom right, rgba(245,158,11,0.06), rgba(234,179,8,0.06))',
      badgeBackground: 'rgba(245,158,11,0.1)',
      planTitle: 'Monitor Portfolio Floor',
      needsSwitch: false,
    }
  }
  return {
    label: 'Healthy',
    action: 'Keep tracking',
    icon: '✅',
    color: '#16a34a',
    scoreColor: '#15803d',
    scoreClass: 'text-green-500',
    borderColor: 'rgba(22,163,74,0.25)',
    background: 'linear-gradient(to bottom right, rgba(22,163,74,0.06), rgba(16,185,129,0.06))',
    badgeBackground: 'rgba(22,163,74,0.1)',
    planTitle: 'Track Portfolio Floor',
    needsSwitch: false,
  }
}
