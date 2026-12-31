import React, { useEffect, useMemo, useState } from 'react';
import {
  Pressable, ScrollView, StyleSheet, Text, TextInput, View, useColorScheme
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

import { loadResearch, type ResearchSnapshot } from './researchApi';
import { loadGithubUniverse, loadGithubHistory, type GithubBar } from './githubData';

const tabs = ['Home', 'Scan', 'Portfolio', 'More'] as const;
type Tab = typeof tabs[number];

const moduleLabels: Record<string, string> = {
  market_structure: 'Market structure',
  ipda: 'IPDA 20 / 40 / 60',
  zone_lifecycle: 'FVG and order-block lifecycle',
  multitimeframe: 'Multi-timeframe SMC',
  broker_confluence: 'Broker confluence',
  combined_strategy: 'Combined strategy',
};

type Palette = {
  bg: string; card: string; cardAlt: string; text: string; muted: string;
  accent: string; border: string; warning: string; positive: string;
};

function Shell() {
  const [tab, setTab] = useState<Tab>('Home');
  const [snapshot, setSnapshot] = useState<ResearchSnapshot | null>(null);
  const [status, setStatus] = useState('Not configured');
  const [query, setQuery] = useState('');
  const [selectedSymbol, setSelectedSymbol] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [archiveBars, setArchiveBars] = useState<GithubBar[]>([]);
  const [archiveStatus, setArchiveStatus] = useState('No symbol selected');
  const [archiveCutoff, setArchiveCutoff] = useState('');
  const dark = useColorScheme() === 'dark';

  const colors: Palette = dark
    ? { bg:'#0b111b', card:'#121d2b', cardAlt:'#172535', text:'#e6edf5', muted:'#98a8bc',
        accent:'#45d6c5', border:'#293749', warning:'#f0d78e', positive:'#8fe3bf' }
    : { bg:'#f3f6fa', card:'#ffffff', cardAlt:'#eaf0f6', text:'#162234', muted:'#526277',
        accent:'#087b72', border:'#d4dde7', warning:'#8b5a00', positive:'#08734c' };

  useEffect(() => {
    const origin = process.env.EXPO_PUBLIC_API_ORIGIN;
    setSnapshot(null);
    setSelectedSymbol('');
    if (!origin) {
      let active = true;
      setStatus('Loading GitHub research snapshot…');
      loadGithubUniverse()
        .then(value => {
          if (!active) return;
          setSnapshot({
            candidates: value.symbols.length, reviewed: null, symbols: value.symbols,
            marketStatus: 'Historical archive only',
            marketNote: 'GitHub candidate universe snapshot dated ' + value.observedOn + '. Historical OHLCV is loaded per symbol from the GitHub archive; it is not live or independently certified.',
            missingComponents: ['live prices', 'verified session calendar', 'rights-cleared real-time feed'],
            modules: {}
          });
          setStatus('GitHub data loaded · candidate universe snapshot ' + value.observedOn);
        })
        .catch(() => { if (active) setStatus('GitHub snapshot unavailable'); });
      return () => { active = false; };
    }

    const controller = new AbortController();
    let active = true;
    const timer = setTimeout(() => controller.abort(), 10000);
    setStatus('Connecting to read-only research API…');

    loadResearch(origin, controller.signal)
      .then(value => {
        if (active) {
          setSnapshot(value);
          setStatus('Research API connected');
        }
      })
      .catch(() => {
        if (active) setStatus('Unavailable — check the HTTPS API origin and connection.');
      })
      .finally(() => clearTimeout(timer));

    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [refresh]);

  useEffect(() => {
    let active = true;
    setArchiveBars([]);
    if (!selectedSymbol) { setArchiveStatus('No symbol selected'); return; }
    if (!archiveCutoff) {
      setArchiveStatus('Enter an explicit decision cutoff (YYYY-MM-DD) before loading history.');
      return;
    }
    setArchiveStatus('Loading GitHub historical archive through ' + archiveCutoff + '…');
    loadGithubHistory(selectedSymbol, archiveCutoff)
      .then(value => {
        if (!active) return;
        setArchiveBars(value.rows.slice(-10).reverse());
        setArchiveStatus('GitHub historical archive · latest ≤ cutoff: ' + value.latest + ' · cutoff ' + archiveCutoff + ' · unverified snapshot, not live prices.');
      })
      .catch(error => { if (active) setArchiveStatus(String(error?.message || 'History unavailable')); });
    return () => { active = false; };
  }, [selectedSymbol, archiveCutoff]);

  const visibleSymbols = useMemo(() => {
    const term = query.trim().toUpperCase();
    return (snapshot?.symbols ?? [])
      .filter(symbol => !term || symbol.includes(term))
      .slice(0, 60);
  }, [query, snapshot]);

  const moduleRows = Object.entries(snapshot?.modules ?? {});
  const pageTitle: Record<Tab, string> = {
    Home: 'Market overview',
    Scan: 'Research scanners',
    Portfolio: 'Portfolio intelligence',
    More: 'App settings and safety',
  };

  const Panel = ({ children }: { children: React.ReactNode }) => (
    <View style={[styles.panel, { backgroundColor: colors.card, borderColor: colors.border }]}>
      {children}
    </View>
  );

  const SmallLabel = ({ children }: { children: React.ReactNode }) => (
    <Text style={[styles.smallLabel, { color: colors.muted }]}>{children}</Text>
  );

  const Metric = ({ label, value, note }: { label: string; value: string; note?: string }) => (
    <View style={[styles.metric, { backgroundColor: colors.cardAlt, borderColor: colors.border }]}>
      <SmallLabel>{label}</SmallLabel>
      <Text style={[styles.metricValue, { color: colors.text }]}>{value}</Text>
      {note ? <Text style={[styles.note, { color: colors.muted }]}>{note}</Text> : null}
    </View>
  );

  const actionButton = (label: string, onPress: () => void) => (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={({ pressed }) => [styles.actionButton, {
        backgroundColor: colors.accent, opacity: pressed ? 0.78 : 1
      }]}
    >
      <Text style={styles.actionText}>{label}</Text>
    </Pressable>
  );

  const statusText = (value: string) => {
    if (value === 'research_only') return 'Research only';
    if (value === 'implemented_not_production_certified') return 'Implemented · not production-certified';
    if (value === 'research_test_not_approved') return 'Research test · not approved';
    return value.replaceAll('_', ' ');
  };

  const HomeScreen = () => (
    <>
      <Panel>
        <View style={styles.panelHeading}>
          <View style={styles.flex}>
            <Text style={[styles.panelTitle, { color: colors.text }]}>Data readiness</Text>
            <Text style={[styles.note, { color: colors.muted }]}>{status}</Text>
          </View>
          {actionButton('Refresh', () => setRefresh(value => value + 1))}
        </View>
        <View style={styles.metricsGrid}>
          <Metric label="Candidate equities" value={snapshot?.candidates === null || snapshot?.candidates === undefined ? 'UNKNOWN' : String(snapshot.candidates)} note="Candidate universe only" />
          <Metric label="Canonical reviewed rows" value={snapshot?.reviewed === null || snapshot?.reviewed === undefined ? 'UNKNOWN' : String(snapshot.reviewed)} />
          <Metric label="Market health" value={snapshot?.marketStatus ?? 'UNKNOWN'} note="No live score is published" />
          <Metric label="AI / BUY" value="DISABLED" note="No automated recommendations" />
        </View>
      </Panel>

      <Panel>
        <Text style={[styles.panelTitle, { color: colors.text }]}>Search loaded symbols</Text>
        <Text style={[styles.note, { color: colors.muted }]}>
          This list includes only symbols returned by the read-only API. Candidate-universe membership does not certify a live listing or trading status.
        </Text>
        <TextInput
          accessibilityLabel="Search loaded equity symbols"
          placeholder="Search symbol, e.g. NABIL"
          placeholderTextColor={colors.muted}
          value={query}
          onChangeText={value => setQuery(value.toUpperCase().slice(0, 20))}
          autoCapitalize="characters"
          autoCorrect={false}
          style={[styles.searchInput, { color: colors.text, borderColor: colors.border, backgroundColor: colors.cardAlt }]}
        />
        {snapshot?.symbols === null ? (
          <Text style={[styles.note, { color: colors.warning }]}>Loaded symbol inventory is unavailable. No symbols are inferred.</Text>
        ) : visibleSymbols.length ? (
          <View style={styles.symbolGrid}>
            {visibleSymbols.map(symbol => (
              <Pressable
                key={symbol}
                accessibilityRole="button"
                accessibilityState={{ selected: selectedSymbol === symbol }}
                onPress={() => setSelectedSymbol(symbol)}
                style={[styles.symbolChip, {
                  backgroundColor: selectedSymbol === symbol ? colors.accent : colors.cardAlt,
                  borderColor: colors.border
                }]}
              >
                <Text style={{ color: selectedSymbol === symbol ? '#07151b' : colors.text, fontWeight: '700' }}>{symbol}</Text>
              </Pressable>
            ))}
          </View>
        ) : (
          <Text style={[styles.note, { color: colors.muted }]}>
            {snapshot ? 'No loaded symbol matches this search.' : 'Connect the approved read-only API to view loaded symbols.'}
          </Text>
        )}
        {selectedSymbol ? (
          <View style={[styles.selectionNotice, { borderColor: colors.border, backgroundColor: colors.cardAlt }]}>
            <Text style={[styles.panelTitle, { color: colors.text }]}>{selectedSymbol} · Historical archive</Text>
            <Text style={[styles.note, { color: colors.muted }]}>Decision cutoff (Nepal-local date, YYYY-MM-DD)</Text>
            <TextInput
              accessibilityLabel="Historical decision cutoff date"
              placeholder="YYYY-MM-DD"
              placeholderTextColor={colors.muted}
              value={archiveCutoff}
              onChangeText={value => setArchiveCutoff(value.trim())}
              autoCapitalize="none"
              autoCorrect={false}
              style={[styles.searchInput, { color: colors.text, borderColor: colors.border, backgroundColor: colors.cardAlt }]}
            />
            <Text style={[styles.note, { color: colors.muted }]}>{archiveStatus}</Text>
            {archiveBars.map(bar => (
              <View key={bar.date} style={styles.moduleRow}>
                <Text style={[styles.moduleName, { color: colors.text }]}>{bar.date}</Text>
                <Text style={[styles.note, { color: colors.muted }]}>O {bar.open} · H {bar.high} · L {bar.low} · C {bar.close} · V {bar.volume}</Text>
              </View>
            ))}
          </View>
        ) : null}
      </Panel>

      <Panel>
        <Text style={[styles.panelTitle, { color: colors.text }]}>Market-health note</Text>
        <Text style={[styles.note, { color: colors.muted }]}>{snapshot?.marketNote ?? 'No verified market-health response has been loaded.'}</Text>
        {snapshot?.missingComponents.length ? (
          <Text style={[styles.note, { color: colors.warning }]}>
            Missing evidence: {snapshot.missingComponents.join(', ')}.
          </Text>
        ) : null}
      </Panel>
    </>
  );

  const ScanScreen = () => (
    <>
      <Panel>
        <Text style={[styles.panelTitle, { color: colors.text }]}>Scanner status</Text>
        <Text style={[styles.note, { color: colors.muted }]}>
          These are backend readiness labels, not scan results. No ranking, probability or BUY/SELL action is generated by this screen.
        </Text>
        {moduleRows.length ? moduleRows.map(([key, value]) => (
          <View key={key} style={[styles.moduleRow, { borderBottomColor: colors.border }]}>
            <Text style={[styles.moduleName, { color: colors.text }]}>{moduleLabels[key] ?? key.replaceAll('_', ' ')}</Text>
            <Text style={[styles.note, { color: colors.muted }]}>{statusText(value)}</Text>
          </View>
        )) : (
          <Text style={[styles.note, { color: colors.warning }]}>Module readiness is unavailable until the API connects.</Text>
        )}
      </Panel>
      <Panel>
        <Text style={[styles.panelTitle, { color: colors.text }]}>Decision policy</Text>
        <Text style={[styles.note, { color: colors.muted }]}>
          Insufficient, stale or missing source evidence remains UNKNOWN. Scanner strategy settings are not changed by this mobile display.
        </Text>
        <Text style={[styles.safetyLine, { color: colors.positive }]}>Research only · AI/BUY disabled · No trade execution</Text>
      </Panel>
    </>
  );

  const PortfolioScreen = () => (
    <Panel>
      <Text style={[styles.panelTitle, { color: colors.text }]}>Private portfolio is not connected</Text>
      <Text style={[styles.note, { color: colors.muted }]}>
        Owner-scoped holdings require an authenticated mobile session and privacy acceptance. This preview does not request credentials, access private portfolio endpoints or store personal holdings on the device.
      </Text>
      <View style={[styles.notice, { borderColor: colors.border, backgroundColor: colors.cardAlt }]}>
        <Text style={[styles.panelTitle, { color: colors.warning }]}>UNAVAILABLE — AUTHENTICATION NOT PROVISIONED</Text>
        <Text style={[styles.note, { color: colors.muted }]}>No account data is loaded or simulated.</Text>
      </View>
    </Panel>
  );

  const MoreScreen = () => (
    <>
      <Panel>
        <Text style={[styles.panelTitle, { color: colors.text }]}>Connection</Text>
        <SmallLabel>Build-time API origin</SmallLabel>
        <Text style={[styles.bodyText, { color: colors.text }]}>
          {process.env.EXPO_PUBLIC_API_ORIGIN || 'Not configured'}
        </Text>
        <Text style={[styles.note, { color: colors.muted }]}>
          A dedicated HTTPS origin is required. No API tokens, passwords or private credentials belong in the mobile bundle.
        </Text>
      </Panel>
      <Panel>
        <Text style={[styles.panelTitle, { color: colors.text }]}>Privacy and safety</Text>
        {[
          'Read-only public research GET endpoints only.',
          'No trade execution, AI recommendations or ranking activation.',
          'No local persistence of market responses or personal holdings.',
          'No background refresh, notifications or analytics tracking.',
          'Offline state never displays cached prices or market signals.',
        ].map(item => <Text key={item} style={[styles.bullet, { color: colors.muted }]}>• {item}</Text>)}
      </Panel>
      <Panel>
        <Text style={[styles.panelTitle, { color: colors.text }]}>About this build</Text>
        <Text style={[styles.note, { color: colors.muted }]}>
          NEPSE Elite AI mobile research preview · v0.1.0. Simulator/APK builds are engineering artifacts, not public release approval or physical-device acceptance.
        </Text>
      </Panel>
    </>
  );

  const renderScreen = () => {
    if (tab === 'Home') return <HomeScreen />;
    if (tab === 'Scan') return <ScanScreen />;
    if (tab === 'Portfolio') return <PortfolioScreen />;
    return <MoreScreen />;
  };

  return (
    <SafeAreaView style={[styles.root, { backgroundColor: colors.bg }]}>
      <View style={styles.header}>
        <View style={styles.flex}>
          <Text style={[styles.brand, { color: colors.accent }]}>NEPSE ELITE AI</Text>
          <Text style={[styles.subtitle, { color: colors.muted }]}>Research terminal · Read-only preview</Text>
        </View>
      </View>
      <View style={styles.pageHeading}>
        <Text accessibilityRole="header" style={[styles.title, { color: colors.text }]}>{pageTitle[tab]}</Text>
        <Text style={[styles.note, { color: colors.muted }]}>Evidence-first analytics. No order execution.</Text>
      </View>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        {renderScreen()}
        <Text style={[styles.footerText, { color: colors.muted }]}>
          Missing evidence is UNKNOWN — never a trading signal.
        </Text>
      </ScrollView>
      <View style={[styles.nav, { backgroundColor: colors.card, borderTopColor: colors.border }]}>
        {tabs.map(item => (
          <Pressable
            key={item}
            accessibilityRole="tab"
            accessibilityLabel={item + ' tab'}
            accessibilityState={{ selected: tab === item }}
            onPress={() => setTab(item)}
            style={({ pressed }) => [styles.navItem, { opacity: pressed ? 0.7 : 1 }]}
          >
            <Text style={{ color: tab === item ? colors.accent : colors.muted, fontWeight: tab === item ? '700' : '500' }}>{item}</Text>
          </Pressable>
        ))}
      </View>
    </SafeAreaView>
  );
}

export default function App() {
  return <SafeAreaProvider><Shell /></SafeAreaProvider>;
}

const styles = StyleSheet.create({
  root: { flex: 1 },
  flex: { flex: 1, minWidth: 0 },
  header: { paddingHorizontal: 20, paddingTop: 10, paddingBottom: 8, flexDirection: 'row', alignItems: 'center' },
  brand: { fontSize: 12, fontWeight: '800', letterSpacing: 1.4 },
  subtitle: { marginTop: 3, fontSize: 12 },
  pageHeading: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 4, gap: 4 },
  title: { fontSize: 27, fontWeight: '800' },
  content: { padding: 16, paddingBottom: 28, gap: 14 },
  panel: { padding: 16, borderRadius: 16, borderWidth: 1, gap: 12 },
  panelHeading: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  panelTitle: { fontSize: 16, fontWeight: '700' },
  smallLabel: { fontSize: 11, fontWeight: '700', letterSpacing: 0.5, textTransform: 'uppercase' },
  note: { fontSize: 12, lineHeight: 18 },
  bodyText: { fontSize: 14, fontWeight: '600' },
  metricsGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  metric: { width: '48%', minHeight: 94, padding: 11, borderRadius: 12, borderWidth: 1, gap: 4, flexGrow: 1 },
  metricValue: { fontSize: 17, fontWeight: '800' },
  actionButton: { paddingHorizontal: 13, paddingVertical: 10, borderRadius: 10, alignItems: 'center' },
  actionText: { color: '#061a1d', fontWeight: '800', fontSize: 12 },
  searchInput: { minHeight: 46, borderRadius: 10, borderWidth: 1, paddingHorizontal: 12, fontSize: 15 },
  symbolGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 7 },
  symbolChip: { borderRadius: 9, borderWidth: 1, paddingHorizontal: 12, paddingVertical: 9, minWidth: 60, alignItems: 'center' },
  selectionNotice: { borderWidth: 1, borderRadius: 12, padding: 12, gap: 6 },
  moduleRow: { paddingVertical: 9, borderBottomWidth: StyleSheet.hairlineWidth, gap: 3 },
  moduleName: { fontSize: 14, fontWeight: '600' },
  safetyLine: { fontSize: 12, fontWeight: '800' },
  notice: { borderWidth: 1, borderRadius: 12, padding: 12, gap: 6 },
  bullet: { fontSize: 13, lineHeight: 20 },
  footerText: { textAlign: 'center', fontSize: 11, lineHeight: 16, paddingHorizontal: 16 },
  nav: { flexDirection: 'row', borderTopWidth: StyleSheet.hairlineWidth, paddingHorizontal: 6, paddingTop: 4 },
  navItem: { flex: 1, alignItems: 'center', justifyContent: 'center', minHeight: 54 },
});
