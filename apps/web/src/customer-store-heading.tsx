import { Typography } from '@mui/material';

export function CustomerStoreHeading({name, address}: {name: string; address: string}) {
  return <><Typography variant="h6" fontWeight={800}>{name}</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>{address}</Typography></>;
}
