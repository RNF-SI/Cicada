/**
 * Modeles pour les modules applicatifs (natifs et Docker).
 */

/**
 * Couleurs disponibles pour les tuiles de modules.
 */
export type TileColor = 'primary' | 'salmon' | 'terra-cotta' | 'yellow' | 'pale-green';

export type ModuleType = 'builtin' | 'docker';
export type ModuleAccessMode = 'module' | 'resource';
export type ModuleImageSource = 'local' | 'url' | 'ghcr';
export type ModuleContainerStatus = 'none' | 'installed' | 'running' | 'stopped' | 'error';

/**
 * Interface pour un module applicatif.
 */
export interface Module {
  id: number;
  code: string;
  name: string;
  description?: string;
  icon: string;
  color: TileColor;
  route: string;
  requires_access: boolean;
  access_mode?: ModuleAccessMode;
  access_mode_display?: string;
  is_active?: boolean;
  display_order: number;
  module_type?: ModuleType;
  module_type_display?: string;
  image_source?: ModuleImageSource | '';
  image_source_display?: string;
  image_ref?: string;
  container_name?: string;
  container_port?: number;
  container_status?: ModuleContainerStatus;
  container_status_display?: string;
  module_version?: string;
  last_error?: string;
  has_access?: boolean;
  access_status?: ModuleAccessStatus;
  created_at?: string;
  updated_at?: string;
}

/**
 * Interface pour la creation/mise a jour d'un module.
 */
export interface ModuleCreateUpdate {
  code: string;
  name: string;
  description?: string;
  icon: string;
  color: TileColor;
  route: string;
  requires_access: boolean;
  access_mode?: ModuleAccessMode;
  is_active?: boolean;
  display_order?: number;
}

/**
 * Interface pour le statut d'acces a un module.
 */
export interface ModuleAccessStatus {
  module_code: string;
  requires_access: boolean;
  has_access: boolean;
  status: 'granted' | 'none' | 'pending' | 'approved' | 'rejected' | 'cancelled' | 'expired';
  request_id?: number;
  message: string;
  comment?: string;
  created_at?: string;
  validated_at?: string;
}

/**
 * Disponibilité du démon Docker sur l'instance.
 */
export interface DockerStatus {
  available: boolean;
  docker_version: string;
  api_version: string;
  message: string;
}

/**
 * Image Docker locale inspectée (labels OCI org.cicada.module.*).
 */
export interface DockerLocalImage {
  image_ref: string;
  has_cicada_labels: boolean;
  code: string;
  name: string;
  description: string;
  version: string;
  icon: string;
  color: Exclude<TileColor, 'pale-green'>;
  port: number;
  requires_access: boolean;
  access_mode?: ModuleAccessMode;
  database?: string;
  storage?: string;
  memory_mb?: number;
  cpus?: number;
  size_mb?: number;
  image_id?: string;
}

/**
 * Charge utile d'installation d'un module Docker local.
 */
export interface DockerInstallModuleRequest {
  image_source: ModuleImageSource;
  image_ref: string;
  code: string;
  name: string;
  description?: string;
  icon: string;
  color: Exclude<TileColor, 'pale-green'>;
  container_port: number;
  module_version?: string;
  requires_access: boolean;
  access_mode?: ModuleAccessMode;
  auto_start: boolean;
}

/**
 * Charge utile de mise à jour d'un module Docker existant (données conservées).
 */
export interface DockerUpdateModuleRequest {
  image_ref?: string;
  pull?: boolean;
}

/**
 * Journaux récents d'un conteneur de module.
 */
export interface DockerLogsResponse {
  container_name: string;
  logs: string;
}

/**
 * Session de proxy inverse pour afficher un module Docker dans CICADA.
 */
export interface ModuleLaunchSessionResponse {
  proxy_url: string;
  module_code: string;
  expires_in: number;
  module_origin?: string;
  bootstrap_url?: string;
  bootstrap_ticket?: string;
}
