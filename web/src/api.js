export async function request(path, method = 'GET', payload) {
  const response = await fetch('/api' + path, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'X-DeployBridge-Operator': sessionStorage.getItem('deploybridge-token') || 'demo-operator',
    },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(typeof result.detail === 'string' ? result.detail : 'The request could not be completed');
  }
  return result;
}
