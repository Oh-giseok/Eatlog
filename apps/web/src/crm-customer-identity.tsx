import { Chip, Stack } from '@mui/material';

export type CrmCustomerProfile = {
  store_customer_id: string;
  display_name: string | null;
  membership_linked: boolean;
} | null;

export function CustomerIdentityBadges({ profile }: { profile?: CrmCustomerProfile }) {
  return <Stack component="span" direction="row" flexWrap="wrap" gap={0.5}>
    <Chip component="span" size="small" label="앱 이용자" sx={{ bgcolor: '#E4EEFF', color: '#174A8B', fontWeight: 800 }} />
    {profile?.membership_linked && <Chip component="span" size="small" variant="outlined" label="매장 멤버십" sx={{ bgcolor: '#FFF5DD', borderColor: '#E8B954', color: '#805500', fontWeight: 800 }} />}
  </Stack>;
}
