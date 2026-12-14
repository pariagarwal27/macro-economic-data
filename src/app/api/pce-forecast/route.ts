import { NextRequest, NextResponse } from 'next/server';
import { readPceForecast } from '@/ingest/pce-forecast';

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

export async function GET(request: NextRequest) {
  const requested = request.nextUrl.searchParams.get('runId');
  const runId = requested ? Number(requested) : undefined;
  if (runId !== undefined && (!Number.isSafeInteger(runId) || runId <= 0)) return NextResponse.json({ error: 'Invalid forecast run.' }, { status: 400 });
  try { return NextResponse.json(await readPceForecast(runId), { headers: { 'Cache-Control': 'no-store' } }); }
  catch { return NextResponse.json({ error: 'PCE forecast status could not be read.' }, { status: 503 }); }
}
